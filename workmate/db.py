"""SQLite storage for the WorkMate demo.

The original project kept everything in a Weaviate instance on the company
network. For the public demo all data lives in one SQLite file that is
seeded from the CSV files in ``data/``.

Every guest gets a private copy of the seeded database, so one recruiter's
leave applications or food orders never show up for the next visitor.
"""
from __future__ import annotations

import contextvars
import csv
import os
import random
import shutil
import sqlite3
import tempfile
import uuid
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path

import bcrypt

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
EMPLOYEES_CSV = DATA_DIR / "employees.csv"
MENU_CSV = DATA_DIR / "menu.csv"

# Shared database for registered users. On Streamlit Cloud the disk is
# temporary, so it is re-seeded whenever the app restarts.
SHARED_DB = Path(os.getenv("WORKMATE_DB", tempfile.gettempdir())) / "workmate_shared.db"
if SHARED_DB.is_dir():
    SHARED_DB = SHARED_DB / "workmate_shared.db"
TEMPLATE_DB = Path(tempfile.gettempdir()) / "workmate_template.db"

DEMO_EMP_ID = "1"
DEMO_PASSWORD = "demo123"
WALLET_START = 1500

LEAVE_TYPES = {
    "casual": "casual_leave",
    "sick": "sick_leave",
    "comp_off": "comp_off",
    "accrued": "accrued_leave",
}

# Which database and which employee the current request belongs to.
# The MCP tools read these, so the model can never act for another employee.
current_db: contextvars.ContextVar[str] = contextvars.ContextVar("current_db", default=str(SHARED_DB))
current_emp: contextvars.ContextVar[str] = contextvars.ContextVar("current_emp", default=DEMO_EMP_ID)


@contextmanager
def connect(path: str | None = None):
    """Open the database, commit on success, and always close the file.
    (sqlite3's own "with" only commits; an open file can't be deleted on Windows.)"""
    conn = sqlite3.connect(path or current_db.get(), timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


SCHEMA = """
CREATE TABLE IF NOT EXISTS employees (
    emp_id TEXT PRIMARY KEY, name TEXT, email TEXT, manager_id TEXT,
    manager_name TEXT, manager_email TEXT, team TEXT, designation TEXT, phone TEXT
);
CREATE TABLE IF NOT EXISTS users (
    emp_id TEXT PRIMARY KEY REFERENCES employees(emp_id), password_hash TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS leave_balance (
    emp_id TEXT PRIMARY KEY REFERENCES employees(emp_id),
    casual_leave INTEGER, sick_leave INTEGER, comp_off INTEGER, accrued_leave INTEGER
);
CREATE TABLE IF NOT EXISTS leave_applications (
    id INTEGER PRIMARY KEY AUTOINCREMENT, emp_id TEXT REFERENCES employees(emp_id),
    from_date TEXT, to_date TEXT, days INTEGER, leave_type TEXT, reason TEXT,
    status TEXT DEFAULT 'Approved', applied_on TEXT
);
CREATE TABLE IF NOT EXISTS jira_tickets (
    ticket_id TEXT PRIMARY KEY, title TEXT, description TEXT, status TEXT,
    priority TEXT, assignee_id TEXT REFERENCES employees(emp_id), reporter TEXT,
    team TEXT, created_at TEXT, updated_at TEXT
);
CREATE TABLE IF NOT EXISTS jira_comments (
    id INTEGER PRIMARY KEY AUTOINCREMENT, ticket_id TEXT REFERENCES jira_tickets(ticket_id),
    author TEXT, comment TEXT, created_at TEXT
);
CREATE TABLE IF NOT EXISTS menu (
    food_id TEXT PRIMARY KEY, food_name TEXT, counter TEXT, diet TEXT, price INTEGER,
    calories INTEGER, protein_g INTEGER, rating REAL, spice TEXT, ingredients TEXT,
    description TEXT
);
CREATE TABLE IF NOT EXISTS wallets (
    emp_id TEXT PRIMARY KEY REFERENCES employees(emp_id), balance INTEGER
);
CREATE TABLE IF NOT EXISTS orders (
    order_id TEXT PRIMARY KEY, emp_id TEXT REFERENCES employees(emp_id),
    food_id TEXT REFERENCES menu(food_id), food_name TEXT, counter TEXT,
    quantity INTEGER, amount INTEGER, ordered_at TEXT
);
"""

TICKET_TEMPLATES = [
    ("Fix login timeout on HR portal", "Users are logged out after 2 minutes. Session expiry should be 30 minutes.", "High"),
    ("Add unit tests for leave service", "Cover leave balance deduction and the weekend calculation.", "Medium"),
    ("Upgrade API gateway to latest version", "Current version has a known security issue. Plan the upgrade and test.", "High"),
    ("Dashboard charts load slowly", "Profile the dashboard API and add caching for the summary endpoint.", "Medium"),
    ("Write onboarding doc for new interns", "Short guide covering repo setup, coding standards and the review process.", "Low"),
    ("CSV export breaks on special characters", "Names with commas or quotes break the exported file. Escape values properly.", "Medium"),
    ("Set up CI pipeline for mobile app", "Run lint and tests on every pull request using GitHub Actions.", "Medium"),
    ("Migrate cron jobs to scheduler service", "Move nightly report jobs to the new scheduler and add alerts on failure.", "Low"),
    ("Search returns duplicate results", "Employee search shows the same person twice when they changed teams.", "High"),
    ("Improve error messages in payment flow", "Show clear reasons when a wallet payment fails.", "Low"),
    ("Add dark mode to admin panel", "Follow the design system tokens for colors.", "Low"),
    ("Investigate memory leak in worker", "Worker memory grows by 200 MB per day. Find the cause and fix.", "High"),
]
STATUSES = ["To Do", "In Progress", "Done"]


def _business_days(start: date, end: date) -> int:
    days, d = 0, start
    while d <= end:
        if d.weekday() < 5:
            days += 1
        d += timedelta(days=1)
    return days


def _seed(conn: sqlite3.Connection) -> None:
    rng = random.Random(42)
    today = date.today()
    conn.executescript(SCHEMA)

    with open(EMPLOYEES_CSV, newline="", encoding="utf-8") as f:
        employees = list(csv.DictReader(f))
    conn.executemany(
        "INSERT INTO employees VALUES (?,?,?,?,?,?,?,?,?)",
        [(e["Id"], e["name"], e["email"], e["manager_id"], e["manager_name"],
          e["manager_email"], e["team"], e["designation"], e["phone_number"]) for e in employees],
    )

    for e in employees:
        intern = e["designation"] == "Intern"
        conn.execute(
            "INSERT INTO leave_balance VALUES (?,?,?,?,?)",
            (e["Id"], rng.randint(3, 8 if intern else 12), rng.randint(2, 6 if intern else 10),
             rng.randint(0, 3), 0 if intern else rng.randint(4, 18)),
        )
        conn.execute("INSERT INTO wallets VALUES (?,?)", (e["Id"], WALLET_START))

        # A few past leaves so the history page is not empty
        for _ in range(rng.randint(1, 3)):
            start = today - timedelta(days=rng.randint(15, 200))
            while start.weekday() >= 5:
                start -= timedelta(days=1)
            end = start + timedelta(days=rng.randint(0, 2))
            ltype = rng.choice(["casual_leave", "sick_leave", "accrued_leave"])
            conn.execute(
                "INSERT INTO leave_applications (emp_id, from_date, to_date, days, leave_type, reason, status, applied_on)"
                " VALUES (?,?,?,?,?,?,?,?)",
                (e["Id"], start.isoformat(), end.isoformat(), _business_days(start, end), ltype,
                 rng.choice(["Family function", "Not feeling well", "Personal work", "Travel"]),
                 "Approved", (start - timedelta(days=3)).isoformat()),
            )

    # Jira tickets: every employee gets 2-4 tickets
    n = 100
    for e in employees:
        for tmpl in rng.sample(TICKET_TEMPLATES, 4 if e["Id"] == DEMO_EMP_ID else rng.randint(2, 4)):
            n += 1
            created = today - timedelta(days=rng.randint(1, 40))
            conn.execute(
                "INSERT INTO jira_tickets VALUES (?,?,?,?,?,?,?,?,?,?)",
                (f"WM-{n}", tmpl[0], tmpl[1], rng.choice(STATUSES), tmpl[2], e["Id"],
                 e["manager_name"], e["team"], created.isoformat(), created.isoformat()),
            )

    with open(MENU_CSV, newline="", encoding="utf-8") as f:
        menu = list(csv.DictReader(f))
    conn.executemany(
        "INSERT INTO menu VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        [(m["food_id"], m["food_name"], m["counter"], m["diet"], int(m["price"]), int(m["calories"]),
          int(m["protein_g"]), float(m["rating"]), m["spice"], m["ingredients"], m["description"]) for m in menu],
    )

    # The demo account: a full leave balance, tickets in every status,
    # a password and one earlier order
    conn.execute("UPDATE leave_balance SET casual_leave=8, sick_leave=6, comp_off=2, accrued_leave=12 WHERE emp_id=?",
                 (DEMO_EMP_ID,))
    demo_tickets = conn.execute("SELECT ticket_id FROM jira_tickets WHERE assignee_id=? ORDER BY ticket_id",
                                (DEMO_EMP_ID,)).fetchall()
    for row, status in zip(demo_tickets, ["In Progress", "To Do", "To Do", "Done"], strict=False):
        conn.execute("UPDATE jira_tickets SET status=? WHERE ticket_id=?", (status, row["ticket_id"]))
    conn.execute(
        "INSERT INTO users VALUES (?,?)",
        (DEMO_EMP_ID, bcrypt.hashpw(DEMO_PASSWORD.encode(), bcrypt.gensalt()).decode()),
    )
    _insert_order(conn, DEMO_EMP_ID, "F201", 1, when=datetime.now() - timedelta(days=1))
    conn.commit()


def _insert_order(conn, emp_id, food_id, qty, when=None):
    item = conn.execute("SELECT * FROM menu WHERE food_id=?", (food_id,)).fetchone()
    amount = item["price"] * qty
    conn.execute(
        "INSERT INTO orders VALUES (?,?,?,?,?,?,?,?)",
        (uuid.uuid4().hex[:8].upper(), emp_id, food_id, item["food_name"], item["counter"], qty, amount,
         (when or datetime.now()).isoformat(timespec="seconds")),
    )
    conn.execute("UPDATE wallets SET balance = balance - ? WHERE emp_id=?", (amount, emp_id))
    return item, amount


def ensure_template() -> Path:
    """Build the seeded template database once per server start."""
    if not TEMPLATE_DB.exists() or TEMPLATE_DB.stat().st_mtime < EMPLOYEES_CSV.stat().st_mtime:
        tmp = TEMPLATE_DB.with_suffix(f".{os.getpid()}.tmp")
        tmp.unlink(missing_ok=True)
        conn = sqlite3.connect(tmp)
        conn.row_factory = sqlite3.Row
        try:
            _seed(conn)
        finally:
            conn.close()
        os.replace(tmp, TEMPLATE_DB)
    return TEMPLATE_DB


def ensure_shared_db() -> str:
    if not SHARED_DB.exists():
        SHARED_DB.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ensure_template(), SHARED_DB)
    return str(SHARED_DB)


def new_guest_db() -> str:
    """A private copy of the seeded data for one guest session."""
    tmpdir = Path(tempfile.gettempdir())
    # Remove guest databases older than a day so the disk does not fill up
    cutoff = datetime.now().timestamp() - 86400
    for old in tmpdir.glob("workmate_guest_*.db"):
        try:
            if old.stat().st_mtime < cutoff:
                old.unlink()
        except OSError:
            pass
    path = tmpdir / f"workmate_guest_{uuid.uuid4().hex}.db"
    shutil.copy(ensure_template(), path)
    return str(path)


# ---------- auth ----------

def register(emp_id: str, password: str, db_path: str) -> tuple[bool, str]:
    emp_id = emp_id.strip()
    with connect(db_path) as conn:
        if not conn.execute("SELECT 1 FROM employees WHERE emp_id=?", (emp_id,)).fetchone():
            return False, "No employee with this ID. Use an ID between 1 and 1000."
        if conn.execute("SELECT 1 FROM users WHERE emp_id=?", (emp_id,)).fetchone():
            return False, "This employee ID is already registered. Please log in."
        conn.execute("INSERT INTO users VALUES (?,?)",
                     (emp_id, bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()))
    return True, "Registered. You can log in now."


def login(emp_id: str, password: str, db_path: str) -> bool:
    with connect(db_path) as conn:
        row = conn.execute("SELECT password_hash FROM users WHERE emp_id=?", (emp_id.strip(),)).fetchone()
    return bool(row) and bcrypt.checkpw(password.encode(), row["password_hash"].encode())


# ---------- read helpers for the dashboard pages ----------

def employee(emp_id: str, db_path: str | None = None) -> dict | None:
    with connect(db_path) as conn:
        row = conn.execute("SELECT * FROM employees WHERE emp_id=?", (emp_id,)).fetchone()
    return dict(row) if row else None


def leave_balance(emp_id: str, db_path: str | None = None) -> dict:
    with connect(db_path) as conn:
        row = conn.execute("SELECT * FROM leave_balance WHERE emp_id=?", (emp_id,)).fetchone()
    return dict(row) if row else {}


def leave_history(emp_id: str, db_path: str | None = None, limit: int = 50) -> list[dict]:
    with connect(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM leave_applications WHERE emp_id=? ORDER BY from_date DESC LIMIT ?", (emp_id, limit)
        ).fetchall()
    return [dict(r) for r in rows]


def tickets(emp_id: str, db_path: str | None = None) -> list[dict]:
    with connect(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM jira_tickets WHERE assignee_id=? ORDER BY updated_at DESC, ticket_id DESC", (emp_id,)
        ).fetchall()
    return [dict(r) for r in rows]


def wallet(emp_id: str, db_path: str | None = None) -> int:
    with connect(db_path) as conn:
        row = conn.execute("SELECT balance FROM wallets WHERE emp_id=?", (emp_id,)).fetchone()
    return row["balance"] if row else 0


def orders(emp_id: str, db_path: str | None = None, limit: int = 50) -> list[dict]:
    with connect(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM orders WHERE emp_id=? ORDER BY ordered_at DESC LIMIT ?", (emp_id, limit)
        ).fetchall()
    return [dict(r) for r in rows]


def menu_items(db_path: str | None = None) -> list[dict]:
    with connect(db_path) as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM menu").fetchall()]
