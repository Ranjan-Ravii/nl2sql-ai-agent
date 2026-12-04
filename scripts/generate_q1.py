import argparse
import json
import os
from pathlib import Path

import psycopg
from dotenv import load_dotenv
from openai import OpenAI

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def read_schema(cursor) -> str:
    cursor.execute("""
        SELECT table_name, column_name, data_type
        FROM information_schema.columns
        WHERE table_schema = 'public'
        ORDER BY table_name, ordinal_position
    """)

    tables = {}
    for table, column, data_type in cursor.fetchall():
        tables.setdefault(table, []).append(f"{column} {data_type}")

    if not tables:
        raise SystemExit("No visible columns found in the public schema.")

    schema_lines = [
        f"{table}({', '.join(columns)})"
        for table, columns in tables.items()
    ]

    cursor.execute("""
        SELECT tbl.relname, pg_get_constraintdef(con.oid)
        FROM pg_constraint AS con
        JOIN pg_class AS tbl ON tbl.oid = con.conrelid
        JOIN pg_namespace AS ns ON ns.oid = tbl.relnamespace
        WHERE ns.nspname = 'public'
          AND con.contype = 'f'
        ORDER BY tbl.relname, con.conname
    """)

    schema_lines.extend(
        f"{table}: {foreign_key}"
        for table, foreign_key in cursor.fetchall()
        if table in tables
    )
    return "\n".join(schema_lines)


def clean_sql(content: str | None) -> str:
    sql = (content or "").strip()
    lines = sql.splitlines()

    if (
        len(lines) >= 3
        and lines[0].strip().lower() in {"```", "```sql"}
        and lines[-1].strip() == "```"
    ):
        return "\n".join(lines[1:-1]).strip()

    return sql


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("benchmark_id", help="Benchmark to run, such as Q3")
    args = parser.parse_args()

    load_dotenv(PROJECT_ROOT / ".env")
    benchmark_path = PROJECT_ROOT / "benchmarks" / "benchmark.json"
    benchmarks = json.loads(benchmark_path.read_text(encoding="utf-8"))

    case = next(
        (entry for entry in benchmarks if entry["id"] == args.benchmark_id),
        None,
    )
    if case is None:
        parser.error(f"Unknown benchmark ID: {args.benchmark_id}")

    client = OpenAI(
        base_url="http://127.0.0.1:11434/v1",
        api_key="ollama",
        timeout=120.0,
    )

    with psycopg.connect(
        host=os.environ["CHINOOK_HOST"],
        port=os.environ["CHINOOK_PORT"],
        dbname=os.environ["CHINOOK_DB"],
        user=os.environ["CHINOOK_USER"],
        password=os.environ["CHINOOK_PASSWORD"],
        connect_timeout=5,
    ) as connection:
        connection.read_only = True

        with connection.cursor() as cursor:
            cursor.execute("SELECT current_database(), current_user")
            if cursor.fetchone() != ("chinook", "nl2sql_readonly"):
                raise SystemExit("Expected chinook and nl2sql_readonly.")

            schema = read_schema(cursor)
            prompt = f"Schema:\n{schema}\n\nQuestion: {case['question']}"
            print(f"Benchmark: {case['id']}")
            # print(prompt)

            response = client.chat.completions.create(
                model=os.environ["OPENAI_MODEL"],
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "Write one read-only PostgreSQL SELECT query. "
                            "Use only the supplied schema. "
                            "Copy table and column names exactly. "
                            "Return SQL only, without Markdown. "
                            "If the schema cannot answer the question, "
                            "return CANNOT_ANSWER."
                        ),
                    },
                    {"role": "user", "content": prompt},
                ],
                temperature=0,
            )

            choice = response.choices[0]
            generated_sql = clean_sql(choice.message.content)

            print(f"Model: {response.model}")
            if not generated_sql or generated_sql == "CANNOT_ANSWER":
                raise SystemExit(
                    f"No query returned. Raw reply: {choice.message.content!r}. "
                    f"Finish reason: {choice.finish_reason}."
                )

            print(f"Generated SQL:\n{generated_sql}")
            if input("Run this query against local Chinook? [y/N] ").strip().lower() != "y":
                return

            cursor.execute(case["expected_sql"])
            reference_rows = cursor.fetchall()

            try:
                cursor.execute(generated_sql)
                generated_rows = cursor.fetchall()
            except psycopg.Error as exc:
                raise SystemExit(f"{case['id']} failed during execution: {exc}") from exc

    # print(f"Reference rows: {reference_rows}")
    # print(f"Generated rows: {generated_rows}")

    if generated_rows != reference_rows:
        raise SystemExit(f"{case['id']} failed: results differ.")

    print(f"{case['id']} passed")


if __name__ == "__main__":
    main()