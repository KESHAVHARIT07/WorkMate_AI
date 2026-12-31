# WorkMate AI

[![tests](https://github.com/KESHAVHARIT07/WorkMate_AI/actions/workflows/tests.yml/badge.svg)](https://github.com/KESHAVHARIT07/WorkMate_AI/actions/workflows/tests.yml)

An agentic AI assistant for employees. You ask in plain English, and WorkMate plans the steps, calls tools on three **MCP (Model Context Protocol) servers**, and gets the job done: checking or applying leave, answering HR policy questions, managing Jira tickets, or ordering lunch from the office cafeteria.

**Live demo:** https://workmateai.streamlit.app. Click **"Try the live demo as a guest"**, no sign-up needed.

## What it can do

| Area | Example requests | MCP tools |
|---|---|---|
| HR and leave | "How many leaves do I have left?", "Apply sick leave for tomorrow", "Cancel my leave on Friday", "Who is my manager?" | `get_my_profile`, `get_employee_details`, `search_employees`, `get_leave_balance`, `list_leave_applications`, `apply_leave`, `cancel_leave` |
| HR handbook (RAG) | "Can I carry forward unused leaves?", "How many WFH days are allowed?" | `search_hr_policy` |
| Jira | "Show my To Do tickets", "Create a high priority ticket for the Safari crash", "Move WM-101 to Done" | `list_my_tickets`, `get_ticket`, `create_ticket`, `update_ticket_status`, `add_comment` |
| Cafeteria (RAG) | "Suggest a high-protein veg lunch under ₹150", "Order F307", "What's my wallet balance?" | `search_menu`, `get_food_details`, `get_wallet_balance`, `place_order`, `list_my_orders` |

It also handles multi-step requests, for example *"apply casual leave next Monday and write an email to my manager about it"*. Every answer shows the MCP tool calls the agent made, so you can follow its reasoning.

## Screenshots

| Guest login | Dashboard | Jira tickets |
|---|---|---|
| ![Login page with guest demo button](docs/login.png) | ![Employee dashboard](docs/dashboard.png) | ![Jira tickets page](docs/jira.png) |

## How it works

```mermaid
flowchart LR
    U[Employee] --> S[Streamlit app]
    S --> A[Gemini agent<br/>function calling loop]
    A <-->|MCP client| G[MCP gateway]
    G --> HR[HR MCP server]
    G --> J[Jira MCP server]
    G --> C[Cafeteria MCP server]
    HR --> D[(SQLite)]
    J --> D
    C --> D
    HR --> R[TF-IDF retriever<br/>HR handbook]
    C --> R2[TF-IDF retriever<br/>menu]
```

1. The agent connects an MCP client to the gateway and lists the tools of all three servers.
2. Gemini gets the user's message plus the tool definitions and decides which tools to call.
3. The tools run through MCP and their results go back to Gemini. This repeats (up to 6 rounds) until it can answer.
4. Personal tools always act for the logged-in employee. The employee ID comes from the session, not from the model, so the model cannot act for someone else.

Each MCP server is a separate [FastMCP](https://gofastmcp.com) server and can run alone over HTTP (`python -m workmate.mcp_servers.hr_server`). The app mounts all three in one process so the demo runs on free hosting.

## Project structure

```
streamlit_app.py              Streamlit UI (login, guest demo, dashboard, chat)
tests/                        pytest suite (runs in GitHub Actions)
evals/                        Tool-call accuracy evaluation (36 prompts)
workmate/
  agent.py                    Gemini agent: tool-calling loop over MCP
  gateway.py                  Mounts the three MCP servers
  db.py                       SQLite storage, demo data seeding, per-guest databases
  retriever.py                TF-IDF retrieval for the handbook and menu
  mcp_servers/
    hr_server.py              HR, leave and handbook tools
    jira_server.py            Jira ticket tools
    cafeteria_server.py       Menu, wallet and ordering tools
data/
  employees.csv               1,000 sample employees
  menu.csv                    45 cafeteria dishes
  hr_policy.md                Sample employee handbook
```

## Testing and evaluation

**Tests:** 25 pytest tests cover the database seeding, guest isolation, every MCP tool (including permission checks such as not cancelling another employee's leave), the retriever, and the agent loop with a scripted Gemini stand-in. They run on every push with GitHub Actions on Python 3.12 and 3.13.

```bash
pip install -r requirements-dev.txt
pytest
```

**Agent evaluation:** [evals/run_eval.py](evals/run_eval.py) sends 36 prompts to the real agent (HR, handbook, Jira, cafeteria, multi-step and out-of-scope requests) and checks that it calls the right MCP tools, and asks instead of guessing when information is missing.

<!-- eval-start -->
**Tool-call accuracy: 100.0% (36/36 prompts)** with `gemini-3.5-flash-lite` on 2026-12-31. By category: hr 100%, policy 100%, jira 100%, cafeteria 100%, multi-step 100%, out-of-scope 100%. Full table: [evals/results.md](evals/results.md).
<!-- eval-end -->

## Run it locally

You need Python 3.11+ and a free Gemini API key from [Google AI Studio](https://aistudio.google.com/apikey).

```bash
git clone https://github.com/KESHAVHARIT07/WorkMate_AI.git
cd WorkMate_AI
python -m venv .venv
# Windows: .venv\Scripts\activate     macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
```

Copy `.streamlit/secrets.toml.example` to `.streamlit/secrets.toml` and paste your key into it. Then run:

```bash
streamlit run streamlit_app.py
```

Open http://localhost:8501 and click **Try the live demo as a guest**, or log in with employee ID `1` and password `demo123`.

## Deploy (free) on Streamlit Community Cloud

1. Push this repo to GitHub.
2. Go to [share.streamlit.io](https://share.streamlit.io), click **Create app**, pick this repo, branch `main`, main file `streamlit_app.py`.
3. Under **Advanced settings > Secrets**, paste:
   ```toml
   GEMINI_API_KEY = "your-key"
   GEMINI_MODEL = "gemini-3.5-flash-lite"
   ```
4. Deploy. The demo data is seeded automatically on the first start.

## Tech stack

Python, Streamlit, Gemini (google-genai, native function calling), FastMCP / Model Context Protocol, SQLite, scikit-learn (TF-IDF retrieval), bcrypt.

## History

WorkMate was first built on an organization's private infrastructure: a self-hosted Qwen3 model, a Nomic embedding service, Weaviate and a Jira Cloud account. Those services are only reachable inside that network, so this version replaces them with Gemini, SQLite with TF-IDF retrieval, and a built-in Jira-style tracker with sample data, while keeping the same agent and MCP server design.
