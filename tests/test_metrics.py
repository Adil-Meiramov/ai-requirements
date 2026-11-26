from evaluation.metrics import compute_metrics

def test_metrics_no_over_100_percent():
    """
    Регрессионный тест: 1 найденный дефект при 2 ожидаемых
    не должен давать Precision > 1.0 или Recall > 1.0.
    """
    found = [{"criterion": "REST", "description": "метод GET", "quote": "GET"}]
    expected = [
        {"type": "REST_Safe_Method", "description": "метод GET"},
        {"type": "REST_Status_200", "description": "статус 200"}
    ]
    orig_text = "GET /test"
    m = compute_metrics(found, expected, orig_text)
    
    assert m["precision"] <= 1.0
    assert m["recall"] <= 1.0
    assert m["f1_score"] <= 1.0
    assert m["true_positives"] == 1
    assert m["precision"] == 1.0
    assert m["recall"] == 0.5
