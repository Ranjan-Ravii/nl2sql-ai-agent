import os
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    load_dotenv(PROJECT_ROOT / ".env")

    client = OpenAI(
        base_url="http://127.0.0.1:11434/v1",
        api_key="ollama",
        timeout=120.0,
    )
    artist_schema = """
    Paste the CREATE TABLE artist statement from your Chinook SQL file here.
    """
    response = client.chat.completions.create(
        model=os.environ["OPENAI_MODEL"],
        messages=[
            {
                "role": "system",
                "content": (
                    "Write one read-only PostgreSQL SELECT query using the supplied schema. "
                    "Return SQL only, without Markdown. "
                    "If the question cannot be answered, return CANNOT_ANSWER."
                ),
            },
            {
                "role": "user",
                "content": (
                    f"Schema:\n{artist_schema}\n\n"
                    "Question: How many artists are there?"
                ),
            },
        ],
        temperature=0,
    )

    print(f"Model: {response.model}")
    print(f"Reply: {response.choices[0].message.content}")


if __name__ == "__main__":
    main()
