"""Shared pieces for every WMS agent: model, checkpointer, common middleware.

Each domain agent (agent/inbound.py, agent/master_data.py) calls build_agent()
with its own tools, prompt, tool limits and state middleware.
"""

import logging

from dotenv import load_dotenv
from langchain_openai import ChatOpenAI
from langchain.agents import create_agent
from langchain.agents.middleware import (
    ClearToolUsesEdit,
    ContextEditingMiddleware,
    SummarizationMiddleware,
    ToolCallLimitMiddleware,
)
from langgraph.checkpoint.memory import InMemorySaver

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s"
)

load_dotenv()

model = ChatOpenAI(
    model="gpt-6-luna",
    max_tokens = 800,
    reasoning={"effort": "medium", "summary": "auto"},
)

summariser_model = ChatOpenAI(
    model="gpt-5.4-mini",
    max_tokens = 1500,
    reasoning_effort="medium",
)

# One checkpointer for all agents. Threads stay separate because each agent
# gets its own thread_id from the caller (main.py, chat_cli.py).
checkpointer = InMemorySaver()


def tool_limit(tool_name, run_limit=4):
    """Cap how often one tool may run per user message."""
    return ToolCallLimitMiddleware(
        tool_name = tool_name,
        run_limit = run_limit,
        exit_behavior = "continue",
    )


def _common_middleware():
    # New instances per agent: middleware objects are not shared between graphs.
    return [
        ContextEditingMiddleware(
            edits = [
                ClearToolUsesEdit(
                    trigger = 12000,
                    keep = 3,
                    placeholder = "[tool result removed to save tokens; call the tool again if you need the data]",
                )
            ]
        ),
        SummarizationMiddleware(
            model=summariser_model,
            trigger=("tokens", 12000),
            keep=("messages", 6),
            trim_tokens_to_summarize=12000,
        ),
    ]


def build_agent(tools, system_prompt, tool_limits=(), state_middleware=()):
    """Build one agent. Middleware order: limits, common, then state."""
    return create_agent(
        model=model,
        tools=tools,
        system_prompt=system_prompt,
        checkpointer=checkpointer,
        middleware=[*tool_limits, *_common_middleware(), *state_middleware],
    )
