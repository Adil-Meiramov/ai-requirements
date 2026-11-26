from validator.extractor import extract_requirements, validate_extraction

def test_extract_requirements_basic():
    text = """# Заголовок\n\n## Функциональные требования\n* Ф-1: Порог от 1 000 до 1 000 000 тенге.\n* Ф-2: Возврат уменьшает расходы."""
    reqs = extract_requirements(text)
    assert len(reqs) >= 2
    assert reqs[0].id == "REQ-001"
    assert reqs[0].original_id == "Ф-1"

def test_extraction_validator_empty():
    is_valid, issues = validate_extraction([], "")
    assert not is_valid
    assert len(issues) > 0

def test_extraction_validator_unique_ids():
    text = "Длинный текст документа для теста"
    reqs = extract_requirements(text)
    is_valid, issues = validate_extraction(reqs, text)
    ids = [r.id for r in reqs]
    assert len(ids) == len(set(ids))

def test_extraction_validator_detects_omitted_requirement():
    """
    Эксперимент 1 из ревью: пропущено одно из требований документа.
    """
    from validator.models import RequirementItem
    doc = "1. Сервис должен передавать push клиенту.\n2. Сервис должен логировать ошибки в базу."
    # Передаём только первое требование
    extracted = [RequirementItem(id="REQ-001", section="1", text="Сервис должен передавать push клиенту.", summary="Push")]
    is_valid, issues = validate_extraction(extracted, doc)
    assert not is_valid
    assert any("пропущено" in iss.lower() for iss in issues)

def test_extraction_validator_detects_hallucinated_text():
    """
    Эксперимент 2 из ревью: добавлен выдуманный текст к требованию.
    """
    from validator.models import RequirementItem
    doc = "Сервис должен передавать push клиенту при наступлении события."
    extracted = [RequirementItem(id="REQ-001", section="1", text="Сервис должен передавать push клиенту и удалять всю базу данных.", summary="Push")]
    is_valid, issues = validate_extraction(extracted, doc)
    assert not is_valid
    assert any("отсутствующ" in iss.lower() or "не найден" in iss.lower() for iss in issues)

def test_extraction_validator_detects_empty_requirement():
    """
    Эксперимент 3 из ревью: извлечено пустое требование.
    """
    from validator.models import RequirementItem
    doc = "Сервис должен передавать push клиенту."
    extracted = [RequirementItem(id="REQ-001", section="1", text="   ", summary="")]
    is_valid, issues = validate_extraction(extracted, doc)
    assert not is_valid
    assert any("пустое" in iss.lower() for iss in issues)
