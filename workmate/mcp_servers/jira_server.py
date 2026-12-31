"""Jira MCP server.

The original connected to a real Atlassian Jira with an API token. The demo
uses a built-in ticket tracker with the same fields and statuses, so
recruiters can create and move tickets without a Jira account.

Run it on its own with:  python -m workmate.mcp_servers.jira_server  (port 8002)
"""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from fastmcp import FastMCP

from workmate import db

mcp = FastMCP("workmate-jira", instructions="Jira-style ticket tools for the logged-in employee.")

Status = Literal["To Do", "In Progress", "Done"]
Priority = Literal["Low", "Medium", "High"]


def _me() -> str:
    return db.current_emp.get()


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


@mcp.tool
def list_my_tickets(status: Literal["All", "To Do", "In Progress", "Done"] = "All") -> list[dict]:
    """List Jira tickets assigned to the logged-in employee, optionally only one status."""
    rows = db.tickets(_me())
    if status != "All":
        rows = [r for r in rows if r["status"] == status]
    return [{k: r[k] for k in ("ticket_id", "title", "status", "priority", "reporter", "updated_at")} for r in rows]


@mcp.tool
def get_ticket(ticket_id: str) -> dict:
    """Get the full details and comments of one ticket, e.g. WM-105."""
    tid = ticket_id.strip().upper()
    with db.connect() as conn:
        row = conn.execute("SELECT * FROM jira_tickets WHERE ticket_id=?", (tid,)).fetchone()
        if not row:
            return {"error": f"Ticket {tid} not found"}
        comments = conn.execute(
            "SELECT author, comment, created_at FROM jira_comments WHERE ticket_id=? ORDER BY id", (tid,)
        ).fetchall()
    out = dict(row)
    out["comments"] = [dict(c) for c in comments]
    return out


@mcp.tool
def create_ticket(title: str, description: str, priority: Priority = "Medium") -> dict:
    """Create a new ticket assigned to the logged-in employee. Status starts as To Do."""
    me = db.employee(_me())
    with db.connect() as conn:
        last = conn.execute("SELECT MAX(CAST(SUBSTR(ticket_id, 4) AS INTEGER)) FROM jira_tickets").fetchone()[0] or 100
        tid = f"WM-{last + 1}"
        conn.execute(
            "INSERT INTO jira_tickets VALUES (?,?,?,?,?,?,?,?,?,?)",
            (tid, title.strip(), description.strip(), "To Do", priority, me["emp_id"], me["name"], me["team"],
             _now(), _now()),
        )
    return {"ok": True, "ticket_id": tid, "title": title, "status": "To Do", "priority": priority}


@mcp.tool
def update_ticket_status(ticket_id: str, status: Status) -> dict:
    """Move one of the logged-in employee's tickets to To Do, In Progress or Done."""
    tid = ticket_id.strip().upper()
    with db.connect() as conn:
        row = conn.execute("SELECT status, assignee_id FROM jira_tickets WHERE ticket_id=?", (tid,)).fetchone()
        if not row:
            return {"ok": False, "error": f"Ticket {tid} not found"}
        if row["assignee_id"] != _me():
            return {"ok": False, "error": f"{tid} is not assigned to you"}
        conn.execute("UPDATE jira_tickets SET status=?, updated_at=? WHERE ticket_id=?", (status, _now(), tid))
    return {"ok": True, "ticket_id": tid, "old_status": row["status"], "new_status": status}


@mcp.tool
def add_comment(ticket_id: str, comment: str) -> dict:
    """Add a comment to a ticket."""
    tid = ticket_id.strip().upper()
    me = db.employee(_me())
    with db.connect() as conn:
        if not conn.execute("SELECT 1 FROM jira_tickets WHERE ticket_id=?", (tid,)).fetchone():
            return {"ok": False, "error": f"Ticket {tid} not found"}
        conn.execute("INSERT INTO jira_comments (ticket_id, author, comment, created_at) VALUES (?,?,?,?)",
                     (tid, me["name"], comment.strip(), _now()))
        conn.execute("UPDATE jira_tickets SET updated_at=? WHERE ticket_id=?", (_now(), tid))
    return {"ok": True, "ticket_id": tid, "comment": comment}


if __name__ == "__main__":
    db.current_db.set(db.ensure_shared_db())
    mcp.run(transport="http", host="0.0.0.0", port=8002)
