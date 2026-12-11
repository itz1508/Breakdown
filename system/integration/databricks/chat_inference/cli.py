"""Command-line entry point for Databricks/OpenAI chat inference.

Usage::

    python -m system.integration.databricks.chat_inference.cli "Your prompt here"
    python -m system.integration.databricks.chat_inference.cli --stream "Tell me a story"
    python -m system.integration.databricks.chat_inference.cli --interactive
"""

from __future__ import annotations

import argparse
import logging
import sys

from .client import ChatInferenceClient
from .config import load_settings


def main() -> int:
    """Parse arguments, build a client, and execute the requested action."""
    logging.basicConfig(
        level=logging.WARNING,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    logging.getLogger("system.integration.databricks.chat_inference").setLevel(logging.INFO)

    parser = argparse.ArgumentParser(
        prog="chat-inference",
        description="Thin CLI wrapper around an OpenAI-compatible chat endpoint.",
    )
    parser.add_argument(
        "prompt",
        nargs="*",
        help="Prompt text (everything after the command). Ignored when --interactive.",
    )
    parser.add_argument(
        "-m", "--model",
        help="Override the OPENAI_MODEL environment variable for this run.",
    )
    parser.add_argument(
        "-t", "--temperature",
        type=float,
        default=0.7,
        help="Sampling temperature (default 0.7).",
    )
    parser.add_argument(
        "--max-tokens",
        type=int,
        default=500,
        help="Maximum response tokens (default 500).",
    )
    parser.add_argument(
        "-s", "--stream",
        action="store_true",
        help="Stream response token-by-token.",
    )
    parser.add_argument(
        "-i", "--interactive",
        action="store_true",
        help="Enter an interactive REPL loop (type 'exit' or 'quit' to stop).",
    )
    args = parser.parse_args()

    try:
        settings = load_settings()
    except ValueError:
        logging.exception("Settings validation failed")
        return 1

    client = ChatInferenceClient(settings)
    common = {"model": args.model, "temperature": args.temperature, "max_tokens": args.max_tokens}

    if args.interactive:
        return _interactive(client, common)

    prompt = " ".join(args.prompt).strip()
    if not prompt:
        parser.error("a prompt is required when not using --interactive")

    return _one_shot(client, prompt, stream=args.stream, **common)


def _one_shot(
    client: ChatInferenceClient,
    prompt: str,
    *,
    stream: bool,
    **kwargs: object,
) -> int:
    try:
        if stream:
            for token in client.ask_stream(prompt, **kwargs):
                sys.stdout.write(token)
                sys.stdout.flush()
            sys.stdout.write("\n")
        else:
            print(client.ask(prompt, **kwargs))
        return 0
    except Exception:
        logging.exception("Request failed")
        return 1


def _interactive(client: ChatInferenceClient, common: dict) -> int:
    print("Type 'exit' or 'quit' to stop.\n")
    while True:
        try:
            user_input = input("You: ")
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if user_input.strip().lower() in {"exit", "quit"}:
            break
        try:
            reply = client.ask(user_input, **common)
            print(f"\U0001f916: {reply}")
        except Exception:
            logging.exception("Request failed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
