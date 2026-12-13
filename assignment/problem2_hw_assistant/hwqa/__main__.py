import argparse

from .assistant import Assistant
from .llm import Ollama


def main():
    ap = argparse.ArgumentParser(prog="hwqa", description="Ask about this laptop's hardware.")
    ap.add_argument("question", nargs="*", help="ask one question and exit")
    ap.add_argument("--model", help="Ollama model to use, e.g. qwen2.5:7b")
    args = ap.parse_args()
    bot = Assistant(Ollama(args.model) if args.model else None)

    if args.question:
        print(bot.ask(" ".join(args.question)))
        return
    print("Ask about this machine's hardware. Type 'exit' to quit.")
    while True:
        try:
            q = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return
        if q.lower() in ("exit", "quit"):
            return
        if q:
            print(bot.ask(q))


if __name__ == "__main__":
    main()
