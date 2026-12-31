from evals.run_eval import judge


def test_judge_rules():
    assert judge({"expect": ["a"]}, ["a", "b"])[0]
    assert not judge({"expect": ["a", "b"]}, ["a"])[0]
    assert not judge({"expect": [], "forbid": ["x"]}, ["x"])[0]
    assert judge({"expect": [], "forbid": ["*"]}, [])[0]
    assert not judge({"expect": [], "forbid": ["*"]}, ["anything"])[0]
