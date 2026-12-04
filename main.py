import streamlit as st
from openai import APIError
from agent.runner import stream_turn
from agent.registry import AGENTS, LABELS, DEFAULT_AGENT
import uuid

# Pick the agent. Each agent keeps its own thread and history, so switching
# agents never mixes their conversations.
agent_name = st.sidebar.selectbox(
    "Assistant",
    list(AGENTS),
    index=list(AGENTS).index(DEFAULT_AGENT),
    format_func=lambda name: LABELS.get(name, name),
)

if "chats" not in st.session_state:
    st.session_state.chats = {}
if agent_name not in st.session_state.chats:
    st.session_state.chats[agent_name] = {
        "thread_id": str(uuid.uuid4()),
        "messages": [],
        "reasoning": [],
    }
chat = st.session_state.chats[agent_name]

st.title("Warehouse AI Assistant")
st.caption(LABELS.get(agent_name, agent_name))

# Display previous messages
assistant_index = 0
for message in chat["messages"]:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])
        if message["role"] == "assistant":
            reasoning = (
                chat["reasoning"][assistant_index]
                if assistant_index < len(chat["reasoning"])
                else ""
            )
            if reasoning:
                with st.expander("Reasoning", expanded=False):
                    st.markdown(reasoning)
            assistant_index += 1


prompt = st.chat_input("Ask me about the warehouse...")


if prompt:
    # Save user message
    chat["messages"].append({
        "role": "user",
        "content": prompt
    })

    # Display user message
    with st.chat_message("user"):
        st.markdown(prompt)


    # Assistant
    with st.chat_message("assistant"):

        with st.expander("Reasoning", expanded=False):
            reasoning_placeholder = st.empty()

        response_placeholder = st.empty()

        full_reasoning = ""
        full_response = ""

        try:
            for kind, payload in stream_turn(
                chat["thread_id"],
                prompt,
                agent_name,
            ):
                if kind == "reasoning":
                    full_reasoning += payload
                    reasoning_placeholder.markdown(full_reasoning)
                elif kind == "answer":
                    full_response += payload
                    response_placeholder.markdown(full_response + "▌")
        except APIError as exc:
            print("OpenAI error details:", exc.body, flush=True)
            response_placeholder.empty()
            reasoning_placeholder.empty()
            st.error("The model couldn't complete its request. See the terminal for error details.")
            st.stop()

        # Final render without cursor
        response_placeholder.markdown(full_response)
        if not full_reasoning:
            reasoning_placeholder.markdown("No reasoning content was returned.")


    # Store assistant message in conversation history
    chat["messages"].append({
        "role": "assistant",
        "content": full_response
    })
    chat["reasoning"].append(full_reasoning)