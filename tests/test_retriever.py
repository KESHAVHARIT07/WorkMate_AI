from workmate.retriever import policy_chunks, policy_retriever


def top_section(question):
    i, _ = policy_retriever().search(question, k=1)[0]
    return policy_chunks()[i][0]


def test_policy_search_finds_right_section():
    assert top_section("can I carry forward unused leave to next year") == "Carry forward and encashment"
    assert top_section("how many days can I work from home") == "Work from home"
    assert top_section("what is the notice period if I resign") == "Notice period and resignation"
    assert top_section("comp off expiry") == "Comp off rules"


def test_unrelated_question_scores_low():
    hits = policy_retriever().search("quantum chromodynamics", k=3)
    assert all(score < 0.1 for _, score in hits)
