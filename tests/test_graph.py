from validator.config import load_config
from validator.graph import build_validator_graph

def test_graph_build_and_invoke():
    config = load_config()
    app = build_validator_graph(config)
    assert app is not None

    test_state = {
        "doc_path": "docs/requirements.md",
        "doc_name": "requirements.md",
        "raw_text": "",
        "requirements": [],
        "extraction_valid": False,
        "extraction_retries": 0,
        "quality_results": [],
        "logic_results": {},
        "domain_results": [],
        "raw_defects": [],
        "evidence_checked_defects": [],
        "judge_decisions": [],
        "judge_retries": 0,
        "confirmed_defects": [],
        "unconfirmed_defects": [],
        "contradictions": [],
        "summary": None,
        "full_report": None
    }
    result = app.invoke(test_state)
    assert result["full_report"] is not None
    assert "summary" in result["full_report"]
    assert result["full_report"]["summary"]["total_requirements"] > 0
