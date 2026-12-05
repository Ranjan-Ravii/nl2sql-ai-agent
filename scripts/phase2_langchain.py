import argparse
import json
import os
from collections import Counter
from pathlib import Path

import psycopg
from dotenv import load_dotenv
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate
from langchain_openai import ChatOpenAI
from psycopg import sql

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BENCHMARK_PATH = PROJECT_ROOT / "benchmarks" / "benchmark.json"
MAX_ROWS = 500
ANSWER_SAMPLE_SIZE = 20

SQL_PROMPT = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            "Write one read-only PostgreSQL SELECT query using the supplied schema. "
            "Return SQL only, without Markdown. "
            "If the question cannot be answered, return CANNOT_ANSWER.",
        ),
        ("human", "Schema:\n{schema}\n\nQuestion: {question}"),
    ]
)

ANSWER_PROMPT = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            "Answer in 1 to 3 sentences using only the query result supplied. "
            "Do not invent values or infer totals from a partial sample. "
            "Mention when only a sample is shown. If there are no rows, say so.",
        ),
        (
            "human",
            "Question: {question}\n"
            "SQL: {query}\n"
            "Result sample: {sample}\n"
            "Only a sample is shown: {partial}",
        ),
    ]
)


def connect_to_chinook():
    connection = psycopg.connect(
        host=os.environ["CHINOOK_HOST"],
        port=os.environ["CHINOOK_PORT"],
        dbname=os.environ["CHINOOK_DB"],
        user=os.environ["CHINOOK_USER"],
        password=os.environ["CHINOOK_PASSWORD"],
        connect_timeout=5,
        options="-c statement_timeout=8000",
    )
    connection.read_only = True
    return connection


def read_schema(connection):
    """Build prompt text from readable columns and their foreign keys."""
    columns = connection.execute(
        """
        SELECT
            cls.oid,
            format('%I.%I', ns.nspname, cls.relname),
            quote_ident(attr.attname),
            format_type(attr.atttypid, attr.atttypmod)
        FROM pg_class AS cls
        JOIN pg_namespace AS ns ON ns.oid = cls.relnamespace
        JOIN pg_attribute AS attr ON attr.attrelid = cls.oid
        WHERE ns.nspname = 'public'
          AND cls.relkind IN ('r', 'p', 'v')
          AND attr.attnum > 0
          AND NOT attr.attisdropped
          AND has_column_privilege(cls.oid, attr.attnum, 'SELECT')
        ORDER BY cls.relname, attr.attnum
        """
    ).fetchall()

    tables = {}
    for table_id, name, column, data_type in columns:
        if table_id not in tables:
            tables[table_id] = {"name": name, "columns": {}}
        tables[table_id]["columns"][column] = data_type

    if not tables:
        raise SystemExit("No readable tables found in the public schema.")

    foreign_keys = connection.execute(
        """
        SELECT
            fk.conrelid,
            fk.confrelid,
            array_agg(quote_ident(src.attname) ORDER BY key.position),
            array_agg(quote_ident(dst.attname) ORDER BY key.position)
        FROM pg_constraint AS fk
        CROSS JOIN LATERAL unnest(fk.conkey, fk.confkey)
            WITH ORDINALITY AS key(source_column, target_column, position)
        JOIN pg_attribute AS src
            ON src.attrelid = fk.conrelid AND src.attnum = key.source_column
        JOIN pg_attribute AS dst
            ON dst.attrelid = fk.confrelid AND dst.attnum = key.target_column
        WHERE fk.contype = 'f'
        GROUP BY fk.oid, fk.conrelid, fk.confrelid
        ORDER BY fk.conrelid, fk.confrelid, fk.oid
        """
    ).fetchall()

    lines = []
    for table in tables.values():
        definitions = ", ".join(
            f"{column} {data_type}" for column, data_type in table["columns"].items()
        )
        lines.append(f"TABLE {table['name']} ({definitions})")

    for source_id, target_id, source_columns, target_columns in foreign_keys:
        source = tables.get(source_id)
        target = tables.get(target_id)
        if (
            source
            and target
            and set(source_columns) <= source["columns"].keys()
            and set(target_columns) <= target["columns"].keys()
        ):
            lines.append(
                f"FOREIGN KEY {source['name']} ({', '.join(source_columns)}) "
                f"REFERENCES {target['name']} ({', '.join(target_columns)})"
            )

    return "\n".join(lines)


def load_cases():
    data = json.loads(BENCHMARK_PATH.read_text(encoding="utf-8-sig"))
    if isinstance(data, list):
        return data
    if isinstance(data, dict) and "id" in data:
        return [data]
    raise SystemExit("benchmark.json must contain a case object or a list of cases.")


def execute_query(connection, query):
    # A server-side cursor fetches a bounded result. Each query gets its own
    # transaction so a PostgreSQL error cannot invalidate the next benchmark.
    with connection.transaction():
        with connection.cursor(name="phase2_result") as cursor:
            cursor.execute(sql.SQL(query))
            rows = cursor.fetchmany(MAX_ROWS + 1)
            columns = [column.name for column in cursor.description]

    if len(rows) > MAX_ROWS:
        raise ValueError(f"Result exceeded the {MAX_ROWS}-row benchmark limit.")

    return columns, rows


def results_match(expected_columns, expected_rows, actual_columns, actual_rows, ordered):
    if len(expected_columns) != len(actual_columns):
        return False
    if ordered:
        return expected_rows == actual_rows

    # Preserve duplicates and support rows containing lists or dictionaries.
    def row_counts(rows):
        return Counter(
            json.dumps(row, default=str, sort_keys=True, ensure_ascii=False)
            for row in rows
        )

    return row_counts(expected_rows) == row_counts(actual_rows)


def main():
    parser = argparse.ArgumentParser()
    selection = parser.add_mutually_exclusive_group(required=True)
    selection.add_argument("--id", help="Run one benchmark, for example Q1.")
    selection.add_argument("--all", action="store_true", help="Run all ten benchmarks.")
    parser.add_argument("--show-prompt", action="store_true")
    parser.add_argument("--rephrase", action="store_true")
    parser.add_argument(
        "--schema-file",
        type=Path,
        help="Use the exact schema text from Phase 1 for a controlled comparison.",
    )
    args = parser.parse_args()

    load_dotenv(PROJECT_ROOT / ".env")
    cases = load_cases()
    if args.id:
        cases = [case for case in cases if case["id"] == args.id]
        if not cases:
            raise SystemExit(f"Benchmark {args.id!r} was not found.")
    elif len(cases) != 10 or len({case["id"] for case in cases}) != 10:
        raise SystemExit("--all expects ten benchmark cases with unique IDs.")

    model_name = os.environ["OPENAI_MODEL"]
    model = ChatOpenAI(
        model=model_name,
        base_url="http://127.0.0.1:11434/v1",
        api_key="ollama",
        temperature=0,
        timeout=120,
        max_retries=0,
        use_responses_api=False,
    )
    sql_chain = SQL_PROMPT | model | StrOutputParser()
    answer_chain = ANSWER_PROMPT | model | StrOutputParser()

    correct = 0
    skipped = 0
    print(f"Model: {model_name} | Temperature: 0")

    with connect_to_chinook() as connection:
        with connection.transaction():
            identity = connection.execute(
                "SELECT current_database(), current_user"
            ).fetchone()
            if identity != ("chinook", "nl2sql_readonly"):
                raise SystemExit("Expected chinook and nl2sql_readonly. Check .env.")

            if args.schema_file:
                schema = args.schema_file.read_text(encoding="utf-8-sig")
            else:
                schema = read_schema(connection)

        for case in cases:
            question = case["question"]
            inputs = {"schema": schema, "question": question}
            print(f"\n{case['id']} · {question}")

            if args.show_prompt:
                for message in SQL_PROMPT.format_messages(**inputs):
                    print(f"\n[{message.type}]\n{message.content}")

            try:
                expected_columns, expected_rows = execute_query(
                    connection, case["expected_sql"]
                )
            except (psycopg.Error, ValueError) as error:
                raise SystemExit(f"Invalid reference for {case['id']}: {error}") from error

            generated_sql = sql_chain.invoke(inputs).strip()
            print(f"\nGenerated SQL: {generated_sql}")

            if not generated_sql or generated_sql == "CANNOT_ANSWER":
                print("FAIL · No SQL returned.")
                continue

            decision = input("Run the inspected SELECT? [y/N] ").strip().lower()
            if decision != "y":
                skipped += 1
                print("SKIPPED · Query was not executed.")
                continue

            try:
                actual_columns, actual_rows = execute_query(connection, generated_sql)
            except (psycopg.Error, ValueError) as error:
                print(f"FAIL · {error}")
                continue

            matched = results_match(
                expected_columns,
                expected_rows,
                actual_columns,
                actual_rows,
                ordered=case.get("ordered", False),
            )
            correct += int(matched)

            sample = actual_rows[:ANSWER_SAMPLE_SIZE]
            print(f"Columns: {actual_columns}")
            print(f"Rows ({len(actual_rows)} total): {sample}")
            print("PASS" if matched else "FAIL · Results differ from the reference.")

            if args.rephrase:
                answer = answer_chain.invoke(
                    {
                        "question": question,
                        "query": generated_sql,
                        "sample": json.dumps(
                            {"columns": actual_columns, "rows": sample},
                            default=str,
                            ensure_ascii=False,
                        ),
                        "partial": len(actual_rows) > len(sample),
                    }
                )
                print(f"Answer: {answer.strip()}")

    if skipped:
        print(f"\nRun incomplete · {correct} correct, {skipped} skipped, {len(cases)} cases.")
    else:
        print(f"\nExecution accuracy: {correct}/{len(cases)} ({correct / len(cases):.0%})")


if __name__ == "__main__":
    main()