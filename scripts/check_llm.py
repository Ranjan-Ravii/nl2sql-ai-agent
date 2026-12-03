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
    response = client.chat.completions.create(
        model=os.environ["OPENAI_MODEL"],
        messages=[
            {"role": "system", "content": "Reply with exactly one word."},
            {"role": "user", "content": "Reply with READY."},
        ],
        temperature=0,
    )

    print(f"Model: {response.model}")
    print(f"Reply: {response.choices[0].message.content}")


if __name__ == "__main__":
    main()
