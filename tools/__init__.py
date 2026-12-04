"""Tool lists per agent, used by agent/*.py and the documentation generator.

Each agent gets its own domain tools plus the shared helpers. Keep the lists
small: tool choice gets worse as an agent's list grows.
"""

from tools.helpers import get_datetime, basic_calculator, calculate_percentage
from tools.inbound import INBOUND_TOOLS
from tools.master_data import MASTER_DATA_TOOLS

COMMON_TOOLS = [
    get_datetime,
    basic_calculator,
    calculate_percentage,
]

inbound_tools = INBOUND_TOOLS + COMMON_TOOLS
master_data_tools = MASTER_DATA_TOOLS + COMMON_TOOLS

# agent name -> its full tool list
TOOLS_BY_AGENT = {
    "inbound": inbound_tools,
    "master_data": master_data_tools,
}
