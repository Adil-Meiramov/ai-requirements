import re
from typing import List, Dict, Any, Tuple

def normalize_whitespace(text: str) -> str:
    """Нормализует пробельные символы и переносы строк, сохраняя слова и пунктуацию."""
    return re.sub(r'\s+', ' ', text).strip()

def verify_quote_in_text(quote: str, original_text: str) -> Tuple[bool, float]:
    """
    Строгая проверка подлинности цитаты в исходном документе.
    Полностью исключает ложное подтверждение выдуманных фраз, совпадающих лишь первыми словами.
    
    Правила:
    1. Для сплошной цитаты: полное подстрочное вхождение в нормализованный текст.
    2. Для сокращенной цитаты с многоточием ('...'):
       - каждый фрагмент обязан присутствовать в тексте;
       - фрагменты обязаны следовать строго в том же порядке и не перекрываться.
    """
    if not quote or len(quote.strip()) < 3:
        return False, 0.0

    clean_quote = normalize_whitespace(quote.lower())
    clean_orig = normalize_whitespace(original_text.lower())

    # Проверка на многоточие (пропуск слов автором отчета)
    if '...' in clean_quote or '…' in clean_quote:
        parts = [normalize_whitespace(p) for p in re.split(r'\.\.\.|…', clean_quote) if p.strip()]
        if not parts:
            return False, 0.0

        current_pos = 0
        for part in parts:
            idx = clean_orig.find(part, current_pos)
            if idx == -1:
                return False, 0.0
            current_pos = idx + len(part)

        return True, 1.0

    # Строгое полное совпадение подстроки
    if clean_quote in clean_orig:
        return True, 1.0

    return False, 0.0

def validate_defects_evidence(defects: List[Dict[str, Any]], original_text: str) -> List[Dict[str, Any]]:
    """
    Проверяет доказательства во всех дефектах.
    Устанавливает флаг is_evidence_verified = True ТОЛЬКО при строгом подтверждении.
    """
    validated = []
    for d in defects:
        quote = d.get("quote", "")
        is_verified, score = verify_quote_in_text(quote, original_text)
        d_copy = dict(d)
        d_copy["is_evidence_verified"] = is_verified
        d_copy["evidence_match_score"] = score
        validated.append(d_copy)
    return validated

def validate_contradiction_evidence(contradiction: Dict[str, Any], original_text: str) -> bool:
    """
    Проверяет, что ОБЕ цитаты в противоречии действительно присутствуют в оригинале.
    """
    qa = contradiction.get("quote_a", "")
    qb = contradiction.get("quote_b", "")
    ok_a, _ = verify_quote_in_text(qa, original_text)
    ok_b, _ = verify_quote_in_text(qb, original_text)
    return ok_a and ok_b
