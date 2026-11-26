from validator.evidence import verify_quote_in_text, validate_defects_evidence, validate_contradiction_evidence

def test_verify_quote_exact_match():
    orig = "Держатель активной карты KZT задает целый порог от 1 000 до 1 000 000 тенге."
    quote = "задает целый порог"
    matched, score = verify_quote_in_text(quote, orig)
    assert matched is True
    assert score == 1.0

def test_verify_quote_adversarial_prefix_match():
    """
    Регрессионный тест: фраза с совпадающими первыми словами,
    но сфабрикованным продолжением ОБЯЗАНА быть отклонена (is_verified = False).
    """
    orig = "Система должна сохранять данные в зашифрованном виде."
    fake_quote = "Система должна сохранять данные и отправлять пароль третьим лицам."
    matched, score = verify_quote_in_text(fake_quote, orig)
    assert matched is False
    assert score == 0.0

def test_verify_quote_ellipsis():
    orig = "Проведение покупки, далее пересчет расходов и отправка push уведомления клиенту."
    quote = "Проведение покупки ... отправка push уведомления"
    matched, score = verify_quote_in_text(quote, orig)
    assert matched is True
    assert score == 1.0

def test_verify_contradiction_both_quotes():
    orig = "Правило А разрешено. Правило Б запрещено."
    good_cnt = {"quote_a": "Правило А разрешено", "quote_b": "Правило Б запрещено"}
    bad_cnt = {"quote_a": "Правило А разрешено", "quote_b": "Выдуманная цитата которой нет"}
    assert validate_contradiction_evidence(good_cnt, orig) is True
    assert validate_contradiction_evidence(bad_cnt, orig) is False
