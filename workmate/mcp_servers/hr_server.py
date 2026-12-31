"""HR MCP server: employee directory, leave balance, leave applications and
the HR handbook (retrieval).

Run it on its own with:  python -m workmate.mcp_servers.hr_server
(it then serves MCP over HTTP on port 8001). The Streamlit app mounts it
in-process instead, so the free hosting only needs one process.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Literal

from fastmcp import FastMCP

from workmate import db
from workmate.retriever import policy_chunks, policy_retriever

mcp = FastMCP(
    "workmate-hr",
    instructions="HR tools. All personal tools act for the employee who is logged in.",
)

LeaveType = Literal["casual", "sick", "comp_off", "accrued"]
LABELS = {"casual_leave": "Casual", "sick_leave": "Sick", "comp_off": "Comp off", "accrued_leave": "Accrued"}


def _me() -> str:
    return db.current_emp.get()


def _business_days(start: date, end: date) -> int:
    days, d = 0, start
    while d <= end:
        if d.weekday() < 5:
            days += 1
        d += timedelta(days=1)
    return days


@mcp.tool
def get_my_profile() -> dict:
    """Get the logged-in employee's profile: ID, name, email, phone, designation, team and manager details."""
    emp = db.employee(_me())
    return emp or {"error": "Employee not found"}


@mcp.tool
def get_employee_details(emp_id: str) -> dict:
    """Get directory details (name, email, team, designation, manager) of any employee by employee ID."""
    emp = db.employee(emp_id.strip())
    if not emp:
        return {"error": f"No employee with ID {emp_id}"}
    emp.pop("phone", None)  # phone numbers stay private
    return emp


@mcp.tool
def search_employees(name: str = "", team: str = "", designation: str = "", limit: int = 10) -> list[dict]:
    """Find employees by part of their name, team or designation (e.g. team="Cloud", designation="Intern")."""
    sql = "SELECT emp_id, name, email, team, designation, manager_name FROM employees WHERE 1=1"
    args: list = []
    for col, val in (("name", name), ("team", team), ("designation", designation)):
        if val.strip():
            sql += f" AND {col} LIKE ?"
            args.append(f"%{val.strip()}%")
    sql += " ORDER BY CAST(emp_id AS INTEGER) LIMIT ?"
    args.append(max(1, min(limit, 25)))
    with db.connect() as conn:
        return [dict(r) for r in conn.execute(sql, args).fetchall()]


@mcp.tool
def get_leave_balance() -> dict:
    """Get how many casual, sick, comp off and accrued leaves the logged-in employee has left."""
    bal = db.leave_balance(_me())
    return {LABELS[k]: v for k, v in bal.items() if k in LABELS}


@mcp.tool
def list_leave_applications(limit: int = 10) -> list[dict]:
    """List the logged-in employee's leave applications, newest first."""
    rows = db.leave_history(_me(), limit=max(1, min(limit, 50)))
    for r in rows:
        r["leave_type"] = LABELS.get(r["leave_type"], r["leave_type"])
    return rows


@mcp.tool
def apply_leave(from_date: str, to_date: str, leave_type: LeaveType, reason: str = "") -> dict:
    """Apply leave for the logged-in employee. Dates are YYYY-MM-DD. Only weekdays are counted.
    Ask the user for the leave type if they did not say it; never guess it."""
    try:
        start = datetime.strptime(from_date, "%Y-%m-%d").date()
        end = datetime.strptime(to_date, "%Y-%m-%d").date()
    except ValueError:
        return {"ok": False, "error": "Dates must be in YYYY-MM-DD format."}
    if start < date.today():
        return {"ok": False, "error": "Leave can only be applied for today or later."}
    if start > end:
        return {"ok": False, "error": "Start date is after end date."}
    days = _business_days(start, end)
    if days == 0:
        return {"ok": False, "error": "These dates are all weekend days, so no leave is needed."}

    column = db.LEAVE_TYPES[leave_type]
    emp = _me()
    with db.connect() as conn:
        overlap = conn.execute(
            "SELECT from_date, to_date FROM leave_applications WHERE emp_id=? AND status!='Cancelled'"
            " AND NOT (to_date < ? OR from_date > ?)",
            (emp, start.isoformat(), end.isoformat()),
        ).fetchone()
        if overlap:
            return {"ok": False, "error": f"You already have leave from {overlap['from_date']} to {overlap['to_date']}."}
        left = conn.execute(f"SELECT {column} FROM leave_balance WHERE emp_id=?", (emp,)).fetchone()[0]
        if left < days:
            return {"ok": False, "error": f"Not enough {LABELS[column]} leave: {days} needed, {left} left."}
        conn.execute(f"UPDATE leave_balance SET {column} = {column} - ? WHERE emp_id=?", (days, emp))
        cur = conn.execute(
            "INSERT INTO leave_applications (emp_id, from_date, to_date, days, leave_type, reason, status, applied_on)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (emp, start.isoformat(), end.isoformat(), days, column, reason, "Approved", date.today().isoformat()),
        )
    return {"ok": True, "application_id": cur.lastrowid, "from": start.isoformat(), "to": end.isoformat(),
            "business_days": days, "leave_type": LABELS[column], f"{LABELS[column]} leaves left": left - days}


@mcp.tool
def cancel_leave(application_id: int) -> dict:
    """Cancel one of the logged-in employee's upcoming leave applications and give the days back."""
    emp = _me()
    with db.connect() as conn:
        row = conn.execute("SELECT * FROM leave_applications WHERE id=? AND emp_id=?", (application_id, emp)).fetchone()
        if not row:
            return {"ok": False, "error": "No such leave application for you."}
        if row["status"] == "Cancelled":
            return {"ok": False, "error": "It is already cancelled."}
        if row["from_date"] < date.today().isoformat():
            return {"ok": False, "error": "Past leave cannot be cancelled."}
        conn.execute("UPDATE leave_applications SET status='Cancelled' WHERE id=?", (application_id,))
        conn.execute(f"UPDATE leave_balance SET {row['leave_type']} = {row['leave_type']} + ? WHERE emp_id=?",
                     (row["days"], emp))
    return {"ok": True, "cancelled": application_id, "days_returned": row["days"]}


@mcp.tool
def search_hr_policy(question: str) -> list[dict]:
    """Search the company HR handbook (leave rules, carry forward, work from home, comp off, timings,
    holidays, meal wallet, notice period). Answer only from the returned sections."""
    chunks = policy_chunks()
    hits = policy_retriever().search(question, k=3)
    return [{"section": chunks[i][0], "text": chunks[i][1], "score": round(s, 3)} for i, s in hits] or [
        {"section": "none", "text": "The handbook has nothing on this."}]


if __name__ == "__main__":
    db.current_db.set(db.ensure_shared_db())
    mcp.run(transport="http", host="0.0.0.0", port=8001)
