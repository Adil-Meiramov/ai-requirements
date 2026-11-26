from validator.scoring import calculate_scoring

def test_scoring_zero_requirements():
    res = calculate_scoring([], [], [], [])
    assert res.total_requirements == 0
    assert "INCOMPLETE" in res.verdict

def test_scoring_ready():
    reqs = [{"id": f"REQ-{i}"} for i in range(10)]
    res = calculate_scoring(reqs, [], [], [])
    assert res.rqi_score == 100.0
    assert "READY" in res.verdict

def test_scoring_rejected_on_critical():
    reqs = [{"id": f"REQ-{i}"} for i in range(10)]
    crit_defect = [{"requirement_id": "REQ-1", "severity": "CRITICAL"}]
    res = calculate_scoring(reqs, crit_defect, [], [])
    assert "REJECTED" in res.verdict

def test_scoring_conditional():
    reqs = [{"id": f"REQ-{i}"} for i in range(10)]
    major_defect = [{"requirement_id": "REQ-1", "severity": "MAJOR"}]
    res = calculate_scoring(reqs, major_defect, [], [])
    assert "CONDITIONAL" in res.verdict

def test_scoring_incomplete_coverage():
    reqs = [{"id": f"REQ-{i}"} for i in range(10)]
    res = calculate_scoring(reqs, [], [], [], is_complete_coverage=False)
    assert "INCOMPLETE" in res.verdict
