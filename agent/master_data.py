"""The master data agent: items, vendors, locations and other reference data.

Add tool limits here for any master data tool that pages, and a state
middleware (like agent/state.py) if it needs to track an "active item" across
turns.
"""

from agent.base import build_agent, tool_limit
from prompts.master_data import MASTER_DATA_PROMPT
from tools import master_data_tools

master_data_agent = build_agent(
    tools=master_data_tools,
    system_prompt=MASTER_DATA_PROMPT,
    tool_limits=[
        # One call can make up to 10 API requests (paging), so cap retries.
        tool_limit("get_kind_header"),
    ],
)
