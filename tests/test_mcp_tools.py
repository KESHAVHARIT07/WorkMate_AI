from datetime import date, timedelta

from tests.helpers import call, list_tool_names
from workmate import db


def next_weekday(offset_days=7):
    d = date.today() + timedelta(days=offset_days)
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d


def test_all_three_servers_are_mounted():
    names = list_tool_names()
    assert len(names) == 18
    assert {n.split("_", 1)[0] for n in names} == {"hr", "jira", "cafeteria"}


# ---------- HR ----------

def test_profile_and_directory(guest_db):
    assert call("hr_get_my_profile")["emp_id"] == db.DEMO_EMP_ID
    other = call("hr_get_employee_details", emp_id="2")
    assert other["name"] and "phone" not in other  # phone numbers stay private
    interns = call("hr_search_employees", team="Cloud", designation="Intern", limit=3)
    assert 0 < len(interns) <= 3 and all(e["designation"] == "Intern" for e in interns)


def test_apply_leave_deducts_business_days_only(guest_db):
    monday = next_weekday()
    while monday.weekday() != 0:
        monday += timedelta(days=1)
    sunday = monday + timedelta(days=6)
    res = call("hr_apply_leave", from_date=monday.isoformat(), to_date=sunday.isoformat(), leave_type="accrued")
    assert res["ok"] and res["business_days"] == 5
    assert call("hr_get_leave_balance")["Accrued"] == 12 - 5


def test_apply_leave_rejects_bad_requests(guest_db):
    d = next_weekday()
    past = (date.today() - timedelta(days=3)).isoformat()
    assert not call("hr_apply_leave", from_date=past, to_date=past, leave_type="casual")["ok"]
    assert not call("hr_apply_leave", from_date="31-12-2027", to_date="31-12-2027", leave_type="casual")["ok"]
    assert call("hr_apply_leave", from_date=d.isoformat(), to_date=d.isoformat(), leave_type="casual")["ok"]
    overlap = call("hr_apply_leave", from_date=d.isoformat(), to_date=d.isoformat(), leave_type="sick")
    assert not overlap["ok"] and "already" in overlap["error"]
    far = d + timedelta(days=30)
    too_many = call("hr_apply_leave", from_date=far.isoformat(), to_date=(far + timedelta(days=13)).isoformat(),
                    leave_type="comp_off")
    assert not too_many["ok"] and "Not enough" in too_many["error"]


def test_cancel_leave_returns_days(guest_db):
    d = next_weekday(10)
    app = call("hr_apply_leave", from_date=d.isoformat(), to_date=d.isoformat(), leave_type="sick")
    assert call("hr_get_leave_balance")["Sick"] == 5
    assert call("hr_cancel_leave", application_id=app["application_id"])["ok"]
    assert call("hr_get_leave_balance")["Sick"] == 6
    assert not call("hr_cancel_leave", application_id=app["application_id"])["ok"]


def test_cannot_cancel_someone_elses_leave(guest_db):
    with db.connect() as conn:
        other_id = conn.execute("SELECT id FROM leave_applications WHERE emp_id != ? LIMIT 1",
                                (db.DEMO_EMP_ID,)).fetchone()[0]
    assert not call("hr_cancel_leave", application_id=other_id)["ok"]


def test_policy_tool(guest_db):
    hits = call("hr_search_hr_policy", question="maternity leave weeks")
    assert hits[0]["section"].startswith("Maternity")


# ---------- Jira ----------

def test_ticket_lifecycle(guest_db):
    todo_before = len(call("jira_list_my_tickets", status="To Do"))
    new = call("jira_create_ticket", title="Safari crash", description="Payment page crashes", priority="High")
    assert new["ok"] and new["status"] == "To Do"
    assert len(call("jira_list_my_tickets", status="To Do")) == todo_before + 1
    tid = new["ticket_id"].lower()  # IDs are case-insensitive
    assert call("jira_update_ticket_status", ticket_id=tid, status="In Progress")["new_status"] == "In Progress"
    assert call("jira_add_comment", ticket_id=tid, comment="Looking into it")["ok"]
    full = call("jira_get_ticket", ticket_id=tid)
    assert full["status"] == "In Progress" and full["comments"][0]["comment"] == "Looking into it"


def test_cannot_update_someone_elses_ticket(guest_db):
    with db.connect() as conn:
        other = conn.execute("SELECT ticket_id FROM jira_tickets WHERE assignee_id != ? LIMIT 1",
                             (db.DEMO_EMP_ID,)).fetchone()[0]
    res = call("jira_update_ticket_status", ticket_id=other, status="Done")
    assert not res["ok"] and "not assigned" in res["error"]


# ---------- Cafeteria ----------

def test_menu_search_respects_filters(guest_db):
    hits = call("cafeteria_search_menu", query="protein", diet="veg", max_price=150, min_protein_g=20)
    assert hits and all(h["diet"] == "veg" and h["price"] <= 150 and h["protein_g"] >= 20 for h in hits)
    spicy = call("cafeteria_search_menu", query="spicy paneer", limit=3)
    assert "Paneer" in spicy[0]["food_name"]
    none = call("cafeteria_search_menu", query="pizza", max_price=10)
    assert "note" in none[0]


def test_order_charges_wallet(guest_db):
    before = call("cafeteria_get_wallet_balance")["balance_rupees"]
    res = call("cafeteria_place_order", food_id="f601", quantity=2)
    assert res["ok"] and res["paid_rupees"] == 40
    assert call("cafeteria_get_wallet_balance")["balance_rupees"] == before - 40
    assert call("cafeteria_list_my_orders")[0]["food_id"] == "F601"


def test_order_fails_without_money(guest_db):
    with db.connect() as conn:
        conn.execute("UPDATE wallets SET balance = 10 WHERE emp_id = ?", (db.DEMO_EMP_ID,))
    res = call("cafeteria_place_order", food_id="F105")
    assert not res["ok"] and "Not enough" in res["error"]
    assert not call("cafeteria_place_order", food_id="F999")["ok"]
