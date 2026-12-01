"""Contract command 1:  python run_agent.py --question "..." --as-of 2026-11-30   (prints one JSON object)"""
import argparse

from agent import answer_question, failure
from contract import to_json


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--question", required=True)
    ap.add_argument("--as-of", required=True)
    a = ap.parse_args()
    try:
        result = answer_question(a.question, a.as_of)
    except Exception:
        result = failure("The agent could not complete the request safely.")
    print(to_json(result))


if __name__ == "__main__":
    main()
