from validator.agents.quality_agent import QualityAgent
from validator.agents.domain_agent import DomainAgent
from validator.agents.logic_agent import LogicAgent
from validator.agents.judge_agent import JudgeAgent

def test_quality_agent_detects_unverifiable():
    reqs = [{"id": "REQ-01", "text": "Сервис должен работать быстро и удобно."}]
    agent = QualityAgent(llm=None)
    defects = agent.run(reqs)
    assert len(defects) >= 1
    assert any("Verifiable" in d["criterion"] for d in defects)

def test_domain_agent_detects_get_mutation():
    reqs = [{"id": "REQ-02", "text": "REST type | GET saveLimit для сохранения лимита"}]
    agent = DomainAgent(llm=None)
    defects = agent.run(reqs)
    assert len(defects) >= 1
    assert any(d["severity"] == "CRITICAL" for d in defects)

def test_logic_agent_does_not_flag_consistent_push_rules():
    """
    Регрессионный тест: согласованные требования не должны ошибочно браковаться.
    """
    reqs = [
        {"id": "R1", "text": "Максимум один push за месяц."},
        {"id": "R2", "text": "При изменении порога новый push не отправляется, если уже отправлен один."}
    ]
    agent = LogicAgent(llm=None)
    res = agent.run(reqs)
    assert len(res["contradictions"]) == 0

def test_judge_agent_fallback_does_not_auto_confirm():
    """
    Регрессионный тест: без LLM арбитр обязан переводить дефекты в UNVERIFIED
    и не имеет права подтверждать их автоматически (Issue #2).
    """
    defects = [
        {"requirement_id": "REQ-01", "criterion": "REST", "quote": "GET saveLimit", "severity": "CRITICAL", "is_evidence_verified": True},
        {"requirement_id": "REQ-01", "criterion": "REST", "quote": "GET saveLimit", "severity": "CRITICAL", "is_evidence_verified": True},
        {"requirement_id": "REQ-01", "criterion": "Security", "quote": "cardId in query", "severity": "MAJOR", "is_evidence_verified": True}
    ]
    judge = JudgeAgent(llm=None)
    res = judge.arbitrate(defects, [], "текст")
    assert len(res["confirmed_defects"]) == 0
    assert len(res["unconfirmed_defects"]) >= 1
    assert all(d["status"] == "UNVERIFIED" for d in res["unconfirmed_defects"])

def test_judge_agent_deduplicates_different_criteria():
    defects = [
        {"requirement_id": "REQ-01", "criterion": "REST", "quote": "GET saveLimit", "severity": "CRITICAL"},
        {"requirement_id": "REQ-01", "criterion": "REST", "quote": "GET saveLimit", "severity": "CRITICAL"},
        {"requirement_id": "REQ-01", "criterion": "Security", "quote": "cardId in query", "severity": "MAJOR"}
    ]
    judge = JudgeAgent(llm=None)
    deduped = judge._deduplicate_defects(defects)
    # Должно остаться ровно 2 разных дефекта, а не 1
    assert len(deduped) == 2

def test_judge_agent_handles_none_decision_gracefully():
    """
    Регрессионный тест: если LLM пропускает решение по дефекту (dec is None),
    арбитр не падает с AttributeError, а помечает дефект как UNVERIFIED (Issue #3).
    """
    class MockLLM:
        class Config:
            api_key = "mock_key"
        config = Config()
        def generate_json(self, sys_p, user_p):
            # Модель вернула пустой список решений
            return {"defect_decisions": [], "contradiction_decisions": []}

    judge = JudgeAgent(llm=MockLLM())
    defects = [
        {"defect_id": "DEF-001", "requirement_id": "REQ-01", "criterion": "REST", "quote": "GET saveLimit", "severity": "CRITICAL", "is_evidence_verified": True}
    ]
    res = judge.arbitrate(defects, [], "GET saveLimit")
    assert len(res["confirmed_defects"]) == 0
    assert len(res["unconfirmed_defects"]) == 1
    assert res["unconfirmed_defects"][0]["status"] == "UNVERIFIED"
