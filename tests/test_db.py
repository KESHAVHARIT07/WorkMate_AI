from workmate import db


def test_seed_counts(guest_db):
    with db.connect(guest_db) as conn:
        def count(table):
            return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]

        assert count("employees") == 1000
        assert count("leave_balance") == 1000
        assert count("wallets") == 1000
        assert count("menu") == 45
        assert count("jira_tickets") >= 2000


def test_demo_account_ready(guest_db):
    emp = db.employee(db.DEMO_EMP_ID, guest_db)
    assert emp["name"] == "Siddharth Gokhale"
    assert db.login(db.DEMO_EMP_ID, db.DEMO_PASSWORD, guest_db)
    assert not db.login(db.DEMO_EMP_ID, "wrong", guest_db)
    statuses = {t["status"] for t in db.tickets(db.DEMO_EMP_ID, guest_db)}
    assert statuses == {"To Do", "In Progress", "Done"}
    assert db.leave_balance(db.DEMO_EMP_ID, guest_db)["casual_leave"] == 8


def test_guest_databases_are_isolated(guest_db):
    other = db.new_guest_db()
    with db.connect(guest_db) as conn:
        conn.execute("UPDATE wallets SET balance = 0 WHERE emp_id = ?", (db.DEMO_EMP_ID,))
    assert db.wallet(db.DEMO_EMP_ID, guest_db) == 0
    assert db.wallet(db.DEMO_EMP_ID, other) > 0


def test_register_rules(guest_db):
    ok, _ = db.register("5", "secret", guest_db)
    assert ok and db.login("5", "secret", guest_db)
    assert not db.register("5", "again", guest_db)[0]       # already registered
    assert not db.register("99999", "x", guest_db)[0]        # not an employee
