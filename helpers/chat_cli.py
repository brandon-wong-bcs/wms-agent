"""Chat with the WMS agent in the terminal, without Streamlit.

Run from the project root:
    python -m helpers.chat_cli                      (inbound agent)
    python -m helpers.chat_cli --agent master_data

Type a question and press Enter. Type "exit" (or press Ctrl+C) to quit.
"""

import argparse
import uuid

from openai import APIError

# stream_turn is the same function the Streamlit app uses.
# Importing it also loads the agents, the tools, and your .env settings.
from agent.runner import stream_turn
from agent.registry import AGENTS, LABELS, DEFAULT_AGENT


def main():
    parser = argparse.ArgumentParser(description="Chat with a WMS agent.")
    parser.add_argument("--agent", choices=list(AGENTS), default=DEFAULT_AGENT)
    agent_name = parser.parse_args().agent

    # One thread id for the whole session. The agent's checkpointer uses it to
    # remember earlier turns, so follow-up questions work.
    thread_id = str(uuid.uuid4())

    print(f"Warehouse assistant: {LABELS.get(agent_name, agent_name)}. Type 'exit' to quit.\n")

    while True:
        # Read one line from the user. Ctrl+C or Ctrl+D ends the program.
        try:
            line = input("> ").strip()
        except (KeyboardInterrupt, EOFError):
            print()
            break

        if line.lower() in ("exit", "quit"):
            break
        if not line:
            continue  # ignore empty input

        try:
            # stream_turn yields (kind, payload) events as the agent works.
            for kind, payload in stream_turn(thread_id, line, agent_name):
                if kind == "answer":
                    # end="" keeps the text on one line, flush=True shows each
                    # chunk immediately so the answer appears to stream.
                    print(payload, end="", flush=True)
        except APIError as exc:
            # The runner does not catch model errors, so we do it here.
            print(f"\n[model error: {exc}]")

        print("\n")  # blank line between turns


if __name__ == "__main__":
    main()
