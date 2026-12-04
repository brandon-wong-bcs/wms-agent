"""The inbound agent: purchase orders and receipts."""

from agent.base import build_agent, tool_limit
from agent.state import ReceiptStateMiddleware
from prompts.inbound import INBOUND_PROMPT
from tools import inbound_tools

inbound_agent = build_agent(
    tools=inbound_tools,
    system_prompt=INBOUND_PROMPT,
    tool_limits=[
        tool_limit("get_all_PO_vendor"),
        tool_limit("get_receipt_detail"),
        tool_limit("get_receipt_container"),
    ],
    state_middleware=[ReceiptStateMiddleware()],
)
