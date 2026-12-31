"""WorkMate AI - Streamlit front end.

Run locally:  streamlit run streamlit_app.py
"""
from __future__ import annotations

import asyncio
import html
import json
import os

import pandas as pd
import streamlit as st
from fastmcp import Client

from workmate import db
from workmate.agent import GeminiLLM, _result_value, run_agent
from workmate.gateway import gateway

st.set_page_config(page_title="WorkMate AI", page_icon="🤖", layout="wide", initial_sidebar_state="expanded")

USER_AVATAR, BOT_AVATAR = "👤", "🤖"
EXAMPLES = [
    "How many leaves do I have left?",
    "Apply casual leave for next Monday and Tuesday",
    "Can I carry forward my unused leaves?",
    "Show my Jira tickets that are still To Do",
    "Create a high priority ticket: payment page crashes on Safari",
    "Suggest a high-protein veg lunch under ₹150",
    "Write a leave request email to my manager for next Friday",
    "Who is my manager, and which interns are in the Cloud team?",
]
LEAVE_LABELS = {"casual_leave": "Casual", "sick_leave": "Sick", "comp_off": "Comp off", "accrued_leave": "Accrued"}
STATUS_COLORS = {"To Do": "#FF5630", "In Progress": "#36B37E", "Done": "#0052CC"}


# ------------------------------------------------------------------ helpers

def get_api_key() -> str | None:
    try:
        key = st.secrets.get("GEMINI_API_KEY")
    except Exception:
        key = None
    return key or os.getenv("GEMINI_API_KEY")


def get_model() -> str | None:
    try:
        return st.secrets.get("GEMINI_MODEL") or os.getenv("GEMINI_MODEL")
    except Exception:
        return os.getenv("GEMINI_MODEL")


@st.cache_resource
def shared_db_path() -> str:
    return db.ensure_shared_db()


def call_tool(name: str, args: dict):
    """Call one MCP tool directly (used by the Order buttons)."""
    async def _run():
        db.current_db.set(st.session_state.db_path)
        db.current_emp.set(st.session_state.emp_id)
        async with Client(gateway) as client:
            return _result_value(await client.call_tool(name, args, raise_on_error=False))
    return asyncio.run(_run())


def sign_in(emp_id: str, db_path: str, guest: bool):
    st.session_state.update(emp_id=emp_id, db_path=db_path, guest=guest, nav="Home", messages=[])
    st.rerun()


def sign_out():
    for key in list(st.session_state.keys()):
        del st.session_state[key]
    st.rerun()


# ------------------------------------------------------------------ login page

def login_page():
    st.markdown("<h1 style='text-align:center'>WorkMate AI</h1>", unsafe_allow_html=True)
    st.markdown(
        "<p style='text-align:center;font-size:1.1em'>An agentic AI assistant for employees: HR and leave, "
        "Jira tickets and the office cafeteria, from plain English. Built on Gemini and MCP servers.</p>",
        unsafe_allow_html=True)

    left, right = st.columns([1, 1.3], gap="large")
    with left:
        st.markdown("#### 👋 Recruiter or visitor?")
        st.write("Try it instantly with a demo employee account. It is pre-loaded with leave balances, "
                 "Jira tickets and meal wallet money. Your changes stay private to your session.")
        if st.button("🚀 Try the live demo as a guest", type="primary", width="stretch"):
            sign_in(db.DEMO_EMP_ID, db.new_guest_db(), guest=True)

        st.markdown("---")
        tab_login, tab_register = st.tabs(["Login", "Register"])
        with tab_login:
            with st.form("login"):
                emp_id = st.text_input("Employee ID", placeholder="e.g. 1")
                password = st.text_input("Password", type="password")
                if st.form_submit_button("Login", width="stretch"):
                    if db.login(emp_id, password, shared_db_path()):
                        sign_in(emp_id.strip(), shared_db_path(), guest=False)
                    else:
                        st.error("Wrong employee ID or password.")
            st.caption(f"Demo login: employee ID {db.DEMO_EMP_ID}, password {db.DEMO_PASSWORD}")
        with tab_register:
            with st.form("register"):
                new_id = st.text_input("Employee ID (1 to 1000)")
                pw1 = st.text_input("New password", type="password")
                pw2 = st.text_input("Confirm password", type="password")
                if st.form_submit_button("Register", width="stretch"):
                    if not (new_id and pw1):
                        st.error("Enter an employee ID and a password.")
                    elif pw1 != pw2:
                        st.error("Passwords don't match.")
                    else:
                        ok, msg = db.register(new_id, pw1, shared_db_path())
                        (st.success if ok else st.error)(msg)

    with right:
        st.markdown("#### How it works")
        st.markdown(
            """
1. You ask something in plain English, like *"apply sick leave for tomorrow"*.
2. The **Gemini agent** reads the tools published by three **MCP servers**:
   - **HR server**: profile, employee directory, leave balance, apply or cancel leave, HR handbook search (RAG)
   - **Jira server**: list, create and update tickets, add comments
   - **Cafeteria server**: menu search (RAG), meal wallet, ordering
3. It plans the steps, calls the tools, reads the results and answers.
   Every tool call is shown under the answer, so you can see what the agent did.
            """)
        st.markdown("**Try asking:**")
        for ex in EXAMPLES[:5]:
            st.markdown(f"- {ex}")


# ------------------------------------------------------------------ sidebar

def sidebar(emp: dict):
    with st.sidebar:
        st.markdown(f"### {emp['name']}")
        st.caption(f"ID {emp['emp_id']} · {emp['designation']} · {emp['team']}")
        if st.session_state.guest:
            st.info("Guest demo: changes are private to this session.", icon="🧪")

        for page, icon in [("Home", "🏠"), ("ChatBot", "💬"), ("Jira Tickets", "🎫"),
                           ("Orders", "🍽️"), ("Applied Leaves", "📅")]:
            if st.button(f"{icon} {page}", width="stretch",
                         type="primary" if st.session_state.nav == page else "secondary"):
                st.session_state.nav = page
                st.rerun()

        st.markdown("---")
        bal = db.leave_balance(emp["emp_id"], st.session_state.db_path)
        st.markdown("**Leaves remaining**")
        c1, c2 = st.columns(2)
        c1.metric("Casual", bal.get("casual_leave", 0))
        c2.metric("Sick", bal.get("sick_leave", 0))
        c1.metric("Comp off", bal.get("comp_off", 0))
        c2.metric("Accrued", bal.get("accrued_leave", 0))
        st.metric("Meal wallet", f"₹ {db.wallet(emp['emp_id'], st.session_state.db_path)}")

        st.markdown("---")
        c1, c2 = st.columns(2)
        if c1.button("🗑️ Clear chat", width="stretch"):
            st.session_state.messages = []
            st.rerun()
        if c2.button("Logout", width="stretch"):
            sign_out()


# ------------------------------------------------------------------ pages

def home_page(emp: dict):
    st.markdown(f"## Welcome, {emp['name'].split()[0]}! 👋")
    path = st.session_state.db_path
    tickets = db.tickets(emp["emp_id"], path)
    open_tickets = sum(t["status"] != "Done" for t in tickets)
    bal = db.leave_balance(emp["emp_id"], path)
    c1, c2, c3 = st.columns(3)
    c1.metric("Total leaves left", sum(v for k, v in bal.items() if k != "emp_id"))
    c2.metric("Open Jira tickets", open_tickets)
    c3.metric("Meal wallet", f"₹ {db.wallet(emp['emp_id'], path)}")

    left, right = st.columns(2)
    with left:
        st.markdown("#### 🧑‍💼 Employee profile")
        st.table(pd.DataFrame({"": ["ID", "Name", "Designation", "Team", "Email", "Phone"],
                               "Details": [emp["emp_id"], emp["name"], emp["designation"], emp["team"],
                                           emp["email"], emp["phone"]]}).set_index(""))
    with right:
        st.markdown("#### 👥 Reporting to")
        st.table(pd.DataFrame({"": ["Manager", "Manager ID", "Manager email"],
                               "Details": [emp["manager_name"], emp["manager_id"], emp["manager_email"]]}).set_index(""))
        if st.button("💬 Open the AI assistant", type="primary"):
            st.session_state.nav = "ChatBot"
            st.rerun()


def render_steps(steps: list[dict]):
    if not steps:
        return
    with st.expander(f"🔧 Agent steps: {len(steps)} MCP tool call{'s' if len(steps) > 1 else ''}"):
        for i, s in enumerate(steps, 1):
            st.markdown(f"**{i}. {s['server']} → `{s['tool']}`**")
            st.code(f"args:   {json.dumps(s['args'], ensure_ascii=False)}\n"
                    f"result: {json.dumps(s['result'], ensure_ascii=False, default=str)[:1200]}",
                    language="text")


def render_order_buttons(foods: list[dict], msg_index: int):
    if not foods:
        return
    cols = st.columns(min(3, len(foods)))
    for j, f in enumerate(foods[:6]):
        if cols[j % len(cols)].button(f"🛒 Order {f['food_name']} (₹{f['price']})",
                                      key=f"order_{msg_index}_{f['food_id']}", width="stretch"):
            result = call_tool("cafeteria_place_order", {"food_id": f["food_id"], "quantity": 1})
            if isinstance(result, dict) and result.get("ok"):
                text = (f"✅ Ordered **{result['food']}** for ₹{result['paid_rupees']}. "
                        f"Pick it up at the {result['pickup']}. Wallet left: ₹{result['wallet_left']}.")
            else:
                text = f"❌ Order failed: {result.get('error') if isinstance(result, dict) else result}"
            st.session_state.messages.append({"role": "user", "content": f"Order {f['food_name']} ({f['food_id']})"})
            st.session_state.messages.append({"role": "assistant", "content": text,
                                              "steps": [{"server": "Cafeteria server", "tool": "place_order",
                                                         "args": {"food_id": f["food_id"], "quantity": 1},
                                                         "result": result}]})
            st.rerun()


def chat_page(emp: dict):
    st.markdown("## 💬 WorkMate Assistant")
    api_key = get_api_key()
    if not api_key:
        st.error("GEMINI_API_KEY is not set. Add it to .streamlit/secrets.toml (local) "
                 "or the app's Secrets (Streamlit Cloud).")
        return

    messages = st.session_state.messages
    pending = st.session_state.pop("pending_prompt", None)

    if not messages and not pending:
        st.markdown("Ask about your leaves, Jira tickets or lunch. Or tap an example:")
        cols = st.columns(2)
        for i, ex in enumerate(EXAMPLES):
            if cols[i % 2].button(ex, key=f"ex_{i}", width="stretch"):
                st.session_state.pending_prompt = ex
                st.rerun()

    for i, m in enumerate(messages):
        with st.chat_message(m["role"], avatar=USER_AVATAR if m["role"] == "user" else BOT_AVATAR):
            st.markdown(m["content"])
            if m["role"] == "assistant":
                render_steps(m.get("steps", []))
                render_order_buttons(m.get("foods", []), i)

    prompt = st.chat_input("How can I help?") or pending
    if not prompt:
        return

    with st.chat_message("user", avatar=USER_AVATAR):
        st.markdown(prompt)
    with st.chat_message("assistant", avatar=BOT_AVATAR):
        with st.spinner("Thinking and calling tools..."):
            past = [(m["role"], m["content"]) for m in messages]
            try:
                llm = GeminiLLM(api_key, get_model())
                reply = asyncio.run(run_agent(llm, prompt, past, emp["emp_id"], st.session_state.db_path))
                text = reply.text
                steps = [s.__dict__ for s in reply.steps]
                # Order buttons only for dishes the answer actually recommends
                foods = [f for f in reply.foods if f["food_id"] in text]
            except Exception as e:
                text = f"⚠️ The AI service returned an error: {e}"
                if "429" in str(e):
                    text = "⚠️ The free Gemini quota is busy right now. Please wait a minute and try again."
                steps, foods = [], []
    messages.append({"role": "user", "content": prompt})
    messages.append({"role": "assistant", "content": text, "steps": steps, "foods": foods})
    st.rerun()


def jira_page(emp: dict):
    st.markdown("## 🎫 My Jira tickets")
    st.caption("Ask the assistant to create tickets, change a status or add a comment.")
    tickets = db.tickets(emp["emp_id"], st.session_state.db_path)
    if not tickets:
        st.info("No tickets assigned to you.")
        return
    cols = st.columns(2)
    for i, t in enumerate(tickets):
        color = STATUS_COLORS.get(t["status"], "#97A0AF")
        cols[i % 2].markdown(f"""
<div style="border-left:5px solid {color};padding:12px 16px;margin:8px 0;background:white;border-radius:6px;
            box-shadow:0 1px 3px rgba(0,0,0,.15);color:#172B4D;min-height:170px">
  <div style="display:flex;justify-content:space-between;align-items:center">
    <b style="color:{color}">{t['ticket_id']}</b>
    <span style="background:{color};color:white;padding:2px 10px;border-radius:12px;font-size:.8em">{t['status']}</span>
  </div>
  <h4 style="margin:8px 0;color:#172B4D">{html.escape(t['title'])}</h4>
  <p style="margin:4px 0">{html.escape(t['description'])}</p>
  <small>Priority: {t['priority']} · Reporter: {html.escape(t['reporter'])} · Updated: {t['updated_at'][:10]}</small>
</div>""", unsafe_allow_html=True)


def orders_page(emp: dict):
    st.markdown("## 🍽️ My cafeteria orders")
    rows = db.orders(emp["emp_id"], st.session_state.db_path)
    if not rows:
        st.info("No orders yet. Ask the assistant to suggest something!")
        return
    df = pd.DataFrame(rows)[["order_id", "food_id", "food_name", "counter", "quantity", "amount", "ordered_at"]]
    df.columns = ["Order ID", "Food ID", "Dish", "Counter", "Qty", "Paid (₹)", "Ordered at"]
    st.dataframe(df, hide_index=True, width="stretch")


def leaves_page(emp: dict):
    st.markdown("## 📅 My leave applications")
    rows = db.leave_history(emp["emp_id"], st.session_state.db_path)
    if not rows:
        st.info("No leave applications yet.")
        return
    df = pd.DataFrame(rows)
    df["leave_type"] = df["leave_type"].map(LEAVE_LABELS).fillna(df["leave_type"])
    df = df[["id", "from_date", "to_date", "days", "leave_type", "reason", "status", "applied_on"]]
    df.columns = ["ID", "From", "To", "Days", "Type", "Reason", "Status", "Applied on"]
    st.dataframe(df, hide_index=True, width="stretch")


# ------------------------------------------------------------------ main

def main():
    if "emp_id" not in st.session_state:
        login_page()
        return
    emp = db.employee(st.session_state.emp_id, st.session_state.db_path)
    if not emp:
        sign_out()
        return
    sidebar(emp)
    pages = {"Home": home_page, "ChatBot": chat_page, "Jira Tickets": jira_page,
             "Orders": orders_page, "Applied Leaves": leaves_page}
    pages.get(st.session_state.nav, home_page)(emp)


main()
