import streamlit as st
from openai import APIError
from agent.runner import stream_turn
import uuid

if "thread_id" not in st.session_state:
    st.session_state.thread_id = str(uuid.uuid4())

st.title("Warehouse AI Assistant")

# Conversation history
if "messages" not in st.session_state:
    st.session_state.messages = []

if "reasoning" not in st.session_state:
    st.session_state.reasoning = []

# Display previous messages
assistant_index = 0
for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])
        if message["role"] == "assistant":
            reasoning = (
                st.session_state.reasoning[assistant_index]
                if assistant_index < len(st.session_state.reasoning)
                else ""
            )
            if reasoning:
                with st.expander("Reasoning", expanded=False):
                    st.markdown(reasoning)
            assistant_index += 1


prompt = st.chat_input("Ask me about the warehouse...")


if prompt:
    # Save user message
    st.session_state.messages.append({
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
                st.session_state.thread_id,
                prompt,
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
    st.session_state.messages.append({
        "role": "assistant",
        "content": full_response
    })
    st.session_state.reasoning.append(full_reasoning)