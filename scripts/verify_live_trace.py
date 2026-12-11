"""Run the optional MLflow/OpenAI live trace verification with env-injected credentials."""

from __future__ import annotations

import argparse
import json

from observability.live_trace_verification import verify_live_trace


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("message", nargs="?", default="Hello!")
    args = parser.parse_args()
    print(json.dumps(verify_live_trace(args.message), default=str))


if __name__ == "__main__":
    main()
