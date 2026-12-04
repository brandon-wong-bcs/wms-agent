"""Every agent the UI and CLI can talk to, by name."""

from agent.inbound import inbound_agent
from agent.master_data import master_data_agent

AGENTS = {
    "inbound": inbound_agent,
    "master_data": master_data_agent,
}

# Shown in the Streamlit selector and the CLI banner.
LABELS = {
    "inbound": "Inbound Agent",
    "master_data": "Master Data Agent",
}

DEFAULT_AGENT = "master_data"
