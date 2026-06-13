import streamlit as pd
import streamlit as st
import requests
import os
import time

FASTAPI_URL = "http://127.0.0.1:8000"

st.set_page_config(
    page_title="AskFirst Chat Support",
    page_icon="🤖",
    layout="wide"
)

# Initialize Session States
if "current_thread_id" not in st.session_state:
    st.session_state["current_thread_id"] = None
if "api_key_configured" not in st.session_state:
    st.session_state["api_key_configured"] = False

st.sidebar.title("AskFirst AI ⚡")
st.sidebar.caption("Continuous Cross-Thread Universal Memory Client")

# --- Manage Threads ---

def create_new_thread(title):
    try:
        r = requests.post(f"{FASTAPI_URL}/threads", json={"title": title})
        if r.status_code == 201:
            st.session_state["current_thread_id"] = r.json()["id"]
            st.rerun()
    except Exception as e:
        st.sidebar.error("Could not sync with local FastAPI server.")

def delete_thread(thread_id):
    try:
        r = requests.delete(f"{FASTAPI_URL}/threads/{thread_id}")
        if r.status_code == 204:
            st.session_state["current_thread_id"] = None
            st.rerun()
    except Exception:
        pass

# Load all threads
threads = []
try:
    resp = requests.get(f"{FASTAPI_URL}/threads")
    if resp.status_code == 200:
        threads = resp.json()
except Exception:
    st.sidebar.warning("⚠️ FastAPI Backend is offline. Please start uvicorn main:app.")

# Sidebar Controls
new_thread_title = st.sidebar.text_input("New Channel Name", placeholder="e.g. Code Help")
if st.sidebar.button("Create Thread", use_container_width=True):
    if new_thread_title.strip():
        create_new_thread(new_thread_title.strip())

st.sidebar.subheader("Channels")
if not threads:
    st.sidebar.info("Create a thread to begin chatting.")
else:
    for th in threads:
        col1, col2 = st.sidebar.columns([4, 1])
        if st.session_state["current_thread_id"] is None:
            # Auto select first
            st.session_state["current_thread_id"] = threads[0]["id"]

        is_current = th["id"] == st.session_state["current_thread_id"]
        
        # Clickable button for thread selection
        label = f"💬 {th['title']}" if not is_current else f"👉 {th['title']} (Active)"
        if col1.button(label, key=f"select_{th['id']}", use_container_width=True):
            st.session_state["current_thread_id"] = th["id"]
            st.rerun()
            
        if col2.button("🗑️", key=f"del_{th['id']}", help="Delete Thread"):
            delete_thread(th["id"])

# Main Column Layout
col_main, col_memory = st.columns([3, 1])

with col_main:
    st.title("AskFirst Chatroom")
    st.caption("A smart chat app powered by Gemini & SQLite. Every message is logged securely.")

    if st.session_state["current_thread_id"] is not None:
        active_thread = next((t for t in threads if t["id"] == st.session_state["current_thread_id"]), None)
        if active_thread:
            st.subheader(f"Session: {active_thread['title']}")
            
            # Fetch and display chat logs
            try:
                msg_resp = requests.get(f"{FASTAPI_URL}/threads/{active_thread['id']}/messages")
                if msg_resp.status_code == 200:
                    messages = msg_resp.json()
                    
                    # Display historical messages in styled chat bubbles
                    for m in messages:
                        if m["role"] == "user":
                            with st.chat_message("user"):
                                st.markdown(m["content"])
                        else:
                            with st.chat_message("assistant"):
                                st.markdown(m["content"])
                                
                # Input text box
                user_query = st.chat_input("Ask a question...")
                if user_query:
                    # Echo instantly
                    with st.chat_message("user"):
                        st.markdown(user_query)
                        
                    # Call FastAPI backend
                    with st.spinner("Gemini is consulting memories from other database threads..."):
                        r_send = requests.post(
                            f"{FASTAPI_URL}/threads/{active_thread['id']}/messages",
                            json={"content": user_query}
                        )
                        if r_send.status_code == 200:
                            with st.chat_message("assistant"):
                                st.markdown(r_send.json()["content"])
                            st.rerun()
            except Exception as e:
                st.error(f"Error communicating with backend: {str(e)}")
    else:
        st.info("👈 Create or select a conversation thread in the sidebar to begin.")

with col_memory:
    st.subheader("💡 AskFirst Brain")
    st.caption("Active Universal Memory state")
    
    # Render what is currently remembered from other threads
    if threads and st.session_state["current_thread_id"] is not None:
        other_threads = [t for t in threads if t["id"] != st.session_state["current_thread_id"]]
        if not other_threads:
            st.write("Universal Memory is currently empty. Information gets registered as you speak across multiple separate threads.")
        else:
            st.success("Universal Memory Sync holds active logs:")
            for th in other_threads:
                st.markdown(f"**Thread:** \"{th['title']}\"")
                try:
                    msgs_resp = requests.get(f"{FASTAPI_URL}/threads/{th['id']}/messages")
                    if msgs_resp.status_code == 200:
                        m_list = msgs_resp.json()
                        if m_list:
                            latest_user = next((x["content"] for x in reversed(m_list) if x["role"] == "user"), None)
                            if latest_user:
                                st.markdown(f"> *Remembers talking about:* \"{latest_user[:60]}...\"")
                            st.caption(f"{len(m_list)} messages registered in database cache.")
                except Exception:
                    pass
                st.divider()
    else:
        st.write("Universal Memory is ready to bridge your conversations once multiple channels are active.")
