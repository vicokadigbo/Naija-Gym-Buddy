from __future__ import annotations

import json
from typing import Any

import httpx
import streamlit as st


DEFAULT_API_URL = "http://127.0.0.1:8000"
SUGGESTED_QUESTIONS = [
    "I ate 2 wraps of eba, egusi, and beef. How many calories is that?",
    "Should I train today if my legs are still sore?",
    "Is my lat pulldown form right if I pull to chin level?",
]


st.set_page_config(
    page_title="Naija Gym Buddy",
    page_icon="NGB",
    layout="centered",
    initial_sidebar_state="collapsed",
)


st.markdown(
    """
    <style>
    :root {
      --ngb-bg: #070d0a;
      --ngb-panel: #101a15;
      --ngb-panel-soft: #14221b;
      --ngb-green: #24c08b;
      --ngb-lime: #d8f275;
      --ngb-ink: #f3f7ee;
      --ngb-muted: #a7b8ad;
      --ngb-line: rgba(216, 242, 117, 0.16);
      --ngb-orange: #ff9b55;
    }

    html, body, [class*="css"] {
      font-family: Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    }

    .stApp {
      background:
        radial-gradient(circle at 12% 0%, rgba(216, 242, 117, 0.16), transparent 28rem),
        radial-gradient(circle at 88% 12%, rgba(36, 192, 139, 0.14), transparent 24rem),
        linear-gradient(180deg, #070d0a 0%, #0a120e 52%, #050806 100%);
      color: var(--ngb-ink);
    }

    .stApp::before {
      content: "";
      position: fixed;
      inset: 0;
      pointer-events: none;
      background-image:
        linear-gradient(rgba(255,255,255,0.025) 1px, transparent 1px),
        linear-gradient(90deg, rgba(255,255,255,0.025) 1px, transparent 1px);
      background-size: 44px 44px;
      mask-image: linear-gradient(to bottom, black, transparent 72%);
    }

    .main .block-container {
      max-width: 880px;
      padding-top: 2.2rem;
      padding-bottom: 7rem;
    }

    .hero {
      border: 1px solid var(--ngb-line);
      border-radius: 18px;
      background:
        linear-gradient(135deg, rgba(216, 242, 117, 0.09), transparent 38%),
        rgba(16, 26, 21, 0.86);
      box-shadow: 0 24px 70px rgba(0, 0, 0, 0.42);
      padding: 1.5rem 1.5rem 1.35rem;
      margin-bottom: 1rem;
      backdrop-filter: blur(18px);
    }

    .brand-row {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 1rem;
    }

    .brand-mark {
      width: 42px;
      height: 42px;
      border-radius: 12px;
      display: grid;
      place-items: center;
      color: #07100b;
      background: linear-gradient(135deg, var(--ngb-lime), #8fe3b4);
      font-weight: 800;
      letter-spacing: 0;
      box-shadow: 0 10px 28px rgba(216, 242, 117, 0.18), inset 0 -1px 0 rgba(0,0,0,0.18);
    }

    .brand-title {
      font-size: clamp(2rem, 6vw, 4.25rem);
      line-height: 0.95;
      margin: 0.9rem 0 0.45rem;
      letter-spacing: 0;
      color: var(--ngb-ink);
      text-shadow: 0 14px 40px rgba(216, 242, 117, 0.14);
    }

    .brand-copy {
      margin: 0;
      max-width: 680px;
      color: var(--ngb-muted);
      font-size: 1rem;
      line-height: 1.55;
    }

    .status-pill {
      border: 1px solid rgba(216, 242, 117, 0.24);
      color: var(--ngb-lime);
      background: rgba(216, 242, 117, 0.08);
      padding: 0.45rem 0.7rem;
      border-radius: 999px;
      font-size: 0.82rem;
      font-weight: 700;
      white-space: nowrap;
    }

    .prompt-panel {
      border: 1px solid var(--ngb-line);
      border-radius: 16px;
      background: rgba(16, 26, 21, 0.72);
      padding: 1rem;
      margin: 0.75rem 0 1.1rem;
      box-shadow: 0 16px 40px rgba(0, 0, 0, 0.24);
    }

    .prompt-title {
      margin: 0 0 0.65rem;
      color: var(--ngb-ink);
      font-weight: 800;
      font-size: 0.95rem;
    }

    .prompt-grid {
      display: grid;
      grid-template-columns: repeat(3, minmax(0, 1fr));
      gap: 0.65rem;
    }

    .prompt-card {
      border: 1px solid rgba(216, 242, 117, 0.14);
      border-radius: 12px;
      background: rgba(20, 34, 27, 0.94);
      color: #e7f1e9;
      padding: 0.78rem;
      min-height: 92px;
      line-height: 1.35;
      font-size: 0.9rem;
      box-shadow: inset 0 1px 0 rgba(255,255,255,0.04);
    }

    .stChatMessage {
      border-radius: 16px;
      border: 1px solid rgba(216, 242, 117, 0.12);
      background: rgba(16, 26, 21, 0.78);
      color: var(--ngb-ink);
      box-shadow: 0 14px 32px rgba(0, 0, 0, 0.22);
    }

    .stChatMessage [data-testid="stMarkdownContainer"] {
      color: var(--ngb-ink);
    }

    [data-testid="stChatInput"] {
      border-top: 1px solid rgba(216, 242, 117, 0.12);
      background: rgba(7, 13, 10, 0.88);
      backdrop-filter: blur(14px);
    }

    [data-testid="stChatInput"] textarea {
      border-radius: 14px;
      border-color: rgba(216, 242, 117, 0.18);
      background: #101a15;
      color: var(--ngb-ink);
      box-shadow: 0 12px 36px rgba(0, 0, 0, 0.38);
    }

    [data-testid="stChatInput"] textarea::placeholder {
      color: #809086;
    }

    [data-testid="stSidebar"] {
      background: #08100c;
      border-right: 1px solid rgba(216, 242, 117, 0.12);
    }

    [data-testid="stSidebar"] * {
      color: var(--ngb-ink);
    }

    .stTextInput input {
      background: #101a15;
      color: var(--ngb-ink);
      border: 1px solid rgba(216, 242, 117, 0.16);
      border-radius: 10px;
    }

    .stButton button {
      background: linear-gradient(135deg, var(--ngb-lime), var(--ngb-green));
      color: #07100b;
      border: 0;
      border-radius: 10px;
      font-weight: 800;
    }

    .stButton button:hover {
      color: #07100b;
      border: 0;
      filter: brightness(1.04);
    }

    [data-testid="stStatusWidget"],
    header[data-testid="stHeader"] {
      background: transparent;
    }

    .meta {
      color: var(--ngb-muted);
      font-size: 0.78rem;
      margin-top: 0.4rem;
    }

    @media (max-width: 760px) {
      .brand-row {
        align-items: flex-start;
        flex-direction: column;
      }
      .prompt-grid {
        grid-template-columns: 1fr;
      }
    }
    </style>
    """,
    unsafe_allow_html=True,
)


def initialize_state() -> None:
    if "messages" not in st.session_state:
        st.session_state.messages = []
    if "customer_id" not in st.session_state:
        st.session_state.customer_id = None
    if "api_url" not in st.session_state:
        st.session_state.api_url = DEFAULT_API_URL


def send_message(message: str) -> dict[str, Any]:
    payload = {
        "customer_id": st.session_state.customer_id,
        "message": message,
    }
    response = httpx.post(
        f"{st.session_state.api_url.rstrip('/')}/agent/chat",
        json=payload,
        timeout=90,
    )
    response.raise_for_status()
    return response.json()


def stream_message(message: str):
    payload = {
        "customer_id": st.session_state.customer_id,
        "message": message,
    }
    with httpx.stream(
        "POST",
        f"{st.session_state.api_url.rstrip('/')}/agent/chat/stream",
        json=payload,
        timeout=90,
    ) as response:
        response.raise_for_status()
        for line in response.iter_lines():
            if not line:
                continue
            yield json.loads(line)


def render_header() -> None:
    st.markdown(
        """
        <section class="hero">
          <div class="brand-row">
            <div class="brand-mark">NG</div>
            <div class="status-pill">AI fitness coach</div>
          </div>
          <h1 class="brand-title">Naija Gym Buddy</h1>
          <p class="brand-copy">
            Ask about Nigerian meals, calories, workout plans, soreness, gym form, or what to eat next.
            Keep it casual. Your buddy will keep up.
          </p>
        </section>
        """,
        unsafe_allow_html=True,
    )


def render_empty_state() -> None:
    if st.session_state.messages:
        return

    cards = "".join(f'<div class="prompt-card">{question}</div>' for question in SUGGESTED_QUESTIONS)
    st.markdown(
        f"""
        <section class="prompt-panel">
          <p class="prompt-title">Start with a question like:</p>
          <div class="prompt-grid">{cards}</div>
        </section>
        """,
        unsafe_allow_html=True,
    )


def render_sidebar() -> None:
    with st.sidebar:
        st.title("Settings")
        st.session_state.api_url = st.text_input("API URL", value=st.session_state.api_url)
        customer_value = st.text_input("Customer ID", value=st.session_state.customer_id or "")
        st.session_state.customer_id = customer_value.strip() or None

        if st.button("Start fresh", use_container_width=True):
            st.session_state.messages = []
            st.session_state.customer_id = None
            st.rerun()

        st.caption("Run the FastAPI backend first, then chat here.")


def render_chat_history() -> None:
    for message in st.session_state.messages:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])
            meta = message.get("meta")
            if meta:
                st.markdown(f'<div class="meta">{meta}</div>', unsafe_allow_html=True)


def handle_user_message(message: str) -> None:
    st.session_state.messages.append({"role": "user", "content": message})

    with st.chat_message("user"):
        st.markdown(message)

    with st.chat_message("assistant"):
        reply_placeholder = st.empty()
        status_placeholder = st.empty()
        reply = ""
        data: dict[str, Any] = {}

        try:
            for event in stream_message(message):
                event_type = event.get("event")
                if event_type == "status":
                    status_placeholder.markdown(f'<div class="meta">{event.get("message", "")}</div>', unsafe_allow_html=True)
                elif event_type == "metadata":
                    data.update(event)
                    st.session_state.customer_id = event.get("customer_id") or st.session_state.customer_id
                elif event_type == "delta":
                    reply += event.get("text", "")
                    reply_placeholder.markdown(reply)
                elif event_type == "done":
                    data.update(event)
                    reply = event.get("reply") or reply
                    st.session_state.customer_id = event.get("customer_id") or st.session_state.customer_id
                    reply_placeholder.markdown(reply)
                elif event_type == "error":
                    reply = f"The API returned an error: {event.get('detail', 'Unknown error')}"
                    st.error(reply)
                    st.session_state.messages.append({"role": "assistant", "content": reply})
                    return
        except httpx.ConnectError:
            reply = "I cannot reach the API yet. Start the FastAPI server, then try again."
            st.error(reply)
            st.session_state.messages.append({"role": "assistant", "content": reply})
            return
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                data = send_message(message)
                st.session_state.customer_id = data.get("customer_id") or st.session_state.customer_id
                reply = data.get("reply", "I got a response, but it did not include a reply.")
                reply_placeholder.markdown(reply)
            else:
                detail = exc.response.text[:500]
                reply = f"The API returned an error: {detail}"
                st.error(reply)
                st.session_state.messages.append({"role": "assistant", "content": reply})
                return
        except (httpx.HTTPError, json.JSONDecodeError) as exc:
            reply = f"Something went wrong while talking to the API: {exc}"
            st.error(reply)
            st.session_state.messages.append({"role": "assistant", "content": reply})
            return

        status_placeholder.empty()
        reply = reply or data.get("reply", "I got a response, but it did not include a reply.")
        intent = data.get("intent", "unknown")
        tool_used = data.get("tool_used") or "conversation"
        meta = f"Intent: {intent} | Tool: {tool_used}"

        st.markdown(f'<div class="meta">{meta}</div>', unsafe_allow_html=True)
        st.session_state.messages.append({"role": "assistant", "content": reply, "meta": meta})


initialize_state()
render_sidebar()
render_header()
render_empty_state()
render_chat_history()

prompt = st.chat_input(
    "  Ask me anything: food calories, workout form, rest days, or what to eat next..."
)

if prompt:
    handle_user_message(prompt)
