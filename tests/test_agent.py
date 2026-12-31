import asyncio

from tests.helpers import ScriptedLLM
from workmate import db
from workmate.agent import MAX_STEPS, run_agent


def run(llm, message, past=None, db_path=None):
    return asyncio.run(run_agent(llm, message, past or [], db.DEMO_EMP_ID, db_path))


def test_answers_without_tools(guest_db):
    reply = run(ScriptedLLM(["Hello! How can I help?"]), "hi", db_path=guest_db)
    assert reply.text == "Hello! How can I help?" and reply.steps == []


def test_multi_step_tool_use(guest_db):
    llm = ScriptedLLM([
        [("cafeteria_search_menu", {"query": "protein", "diet": "veg", "max_price": 150})],
        [("cafeteria_place_order", {"food_id": "F307"}), ("cafeteria_get_wallet_balance", {})],
        "Ordered the Soya Chunk Protein Bowl (F307).",
    ])
    reply = run(llm, "order a high protein veg lunch under 150", db_path=guest_db)
    assert [s.tool for s in reply.steps] == ["search_menu", "place_order", "get_wallet_balance"]
    assert reply.steps[0].server == "Cafeteria server"
    assert reply.steps[1].result["ok"] is True
    assert reply.foods and all(f["diet"] == "veg" for f in reply.foods)
    # the tool results were sent back to the model
    last_history = llm.histories[-1]
    assert last_history[-1].parts[0].function_response.name == "cafeteria_place_order"


def test_tool_errors_go_back_to_the_model(guest_db):
    llm = ScriptedLLM([[("jira_get_ticket", {"ticket_id": "WM-999999"})], "That ticket does not exist."])
    reply = run(llm, "show WM-999999", db_path=guest_db)
    assert "error" in reply.steps[0].result
    assert reply.text == "That ticket does not exist."


def test_tools_always_act_for_logged_in_employee(guest_db):
    llm = ScriptedLLM([[("hr_get_my_profile", {})], "done"])
    reply = run(llm, "who am I", db_path=guest_db)
    assert reply.steps[0].result["emp_id"] == db.DEMO_EMP_ID


def test_history_is_passed_and_trimmed(guest_db):
    past = [("user", f"q{i}") if i % 2 == 0 else ("assistant", f"a{i}") for i in range(30)]
    llm = ScriptedLLM(["ok"])
    run(llm, "latest", past=past, db_path=guest_db)
    history = llm.histories[0]
    assert len(history) == 11  # last 10 turns + the new message
    assert history[-1].parts[0].text == "latest"


def test_stops_after_max_steps(guest_db):
    llm = ScriptedLLM([[("cafeteria_get_wallet_balance", {})]] * MAX_STEPS)
    reply = run(llm, "loop forever", db_path=guest_db)
    assert len(reply.steps) == MAX_STEPS and "too many steps" in reply.text
