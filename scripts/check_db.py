import os
from pathlib import Path

import psycopg
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    load_dotenv(PROJECT_ROOT / ".env")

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
            database, role = cursor.fetchone()

            print(f"Database: {database}")
            print(f"Role: {role}")

            if (database, role) != ("chinook", "nl2sql_readonly"):
                raise SystemExit("Expected chinook and nl2sql_readonly. Check .env.")

            cursor.execute("SELECT COUNT(*) AS total_artists FROM artist")
            (total_artists,) = cursor.fetchone()

            print(f"Q1 artist count: {total_artists}")
            if total_artists != 275:
                raise SystemExit(f"Q1 failed: expected 275, got {total_artists}")

            print("Q1 passed")


if __name__ == "__main__":
    main()