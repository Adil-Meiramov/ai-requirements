import re
from typing import List, Dict, Any

def _normalize_text(text: str) -> str:
    return re.sub(r'[\s\W_]+', ' ', (text or '').lower()).strip()

def _category_match(found_type: str, exp_type: str) -> bool:
    f_t = found_type.lower()
    e_t = exp_type.lower()
    
    if e_t in f_t or f_t in e_t:
        return True
        
    categories = {
        "unverifiable": ["verifiable", "unverifiable", "subjective", "неизмерим"],
        "incomplete": ["complete", "completeness", "tbd", "todo", "заглушка", "неполн"],
        "rest_method": ["rest", "method", "safe", "get", "безопасн"],
        "rest_status": ["status", "200", "error", "статус"],
        "contradiction": ["contradiction", "противореч", "конфликт"],
        "security": ["security", "pci", "dss", "pan", "cvv", "безопасн"]
    }
    
    for _, syns in categories.items():
        if any(s in f_t for s in syns) and any(s in e_t for s in syns):
            return True
            
    return False

def compute_metrics(
    found_defects: List[Dict[str, Any]],
    expected_defects: List[Dict[str, Any]],
    original_text: str
) -> Dict[str, float]:
    """
    Вычисляет Precision, Recall, F1 и Hallucination Rate.
    Использует строгое сопоставление по типу дефекта и доказательству (evidence),
    исключающее ложные срабатывания на общеупотребительных стоп-словах.
    """
    # 1. Проверка на галлюцинации цитат
    hallucinated_count = 0
    clean_orig = _normalize_text(original_text)

    for d in found_defects:
        quote = d.get("quote") or d.get("evidence") or d.get("quote_a") or ""
        clean_quote = _normalize_text(quote)
        if clean_quote:
            # Проверяем вхождение целой цитаты или фрагментов с многоточием
            if "..." in quote or "…" in quote:
                parts = [_normalize_text(p) for p in re.split(r'\.\.\.|…', quote) if p.strip()]
                pos = 0
                matched = True
                for part in parts:
                    if not part:
                        continue
                    idx = clean_orig.find(part, pos)
                    if idx == -1:
                        matched = False
                        break
                    pos = idx + len(part)
                if not matched:
                    hallucinated_count += 1
            else:
                if clean_quote not in clean_orig:
                    hallucinated_count += 1

    hallucination_rate = round((hallucinated_count / max(1, len(found_defects))) * 100.0, 1)

    # 2. Строгое сопоставление дефектов (1-to-1 Matching)
    matched_expected_indices = set()
    matched_found_indices = set()

    stopwords = {"система", "сервис", "должен", "должна", "должно", "быть", "для", "после", "при", "все", "system", "shall", "must"}

    for f_idx, f in enumerate(found_defects):
        f_type = f.get("defect_type") or f.get("criterion") or f.get("type") or ""
        f_evidence = f.get("evidence") or f.get("quote") or f.get("quote_a") or f.get("description") or ""
        f_req = str(f.get("requirement_id") or f.get("req_a_id") or "")

        norm_f_ev = _normalize_text(f_evidence)
        f_words = set(w for w in norm_f_ev.split() if len(w) > 3 and w not in stopwords)

        for exp_idx, exp in enumerate(expected_defects):
            if exp_idx in matched_expected_indices:
                continue

            exp_type = exp.get("defect_type") or exp.get("type") or ""
            exp_evidence = exp.get("evidence") or exp.get("description") or ""
            exp_req = str(exp.get("requirement_id") or "")

            # Проверяем совместимость категорий
            if not _category_match(f_type, exp_type):
                continue

            # Проверяем совпадение доказательства / требования
            is_match = False
            norm_exp_ev = _normalize_text(exp_evidence)
            exp_words = set(w for w in norm_exp_ev.split() if len(w) > 3 and w not in stopwords)

            # Совпадение по цитате (подстрока)
            if norm_exp_ev and norm_f_ev:
                if norm_exp_ev in norm_f_ev or norm_f_ev in norm_exp_ev:
                    is_match = True
                elif exp_words and f_words:
                    overlap = len(exp_words & f_words) / len(exp_words)
                    if overlap >= 0.5:
                        is_match = True

            # Дополнительное подтверждение по ID требования при наличии
            if not is_match and exp_req and f_req and exp_req != "—":
                if exp_req.lower() in f_req.lower() or f_req.lower() in exp_req.lower():
                    # При совпадении ID требуется хотя бы минимальное совпадение смысла
                    if not exp_words or not f_words or len(exp_words & f_words) > 0:
                        is_match = True

            if is_match:
                matched_expected_indices.add(exp_idx)
                matched_found_indices.add(f_idx)
                break

    true_positives = len(matched_expected_indices)
    total_expected = len(expected_defects)
    total_found = len(found_defects)

    if total_expected == 0:
        precision = 1.0 if total_found == 0 else 0.0
        recall = 1.0
        f1 = 1.0 if total_found == 0 else 0.0
    else:
        recall = min(1.0, round(true_positives / total_expected, 2))
        precision = min(1.0, round(true_positives / max(1, total_found), 2))
        if precision + recall > 0:
            f1 = min(1.0, round(2 * (precision * recall) / (precision + recall), 2))
        else:
            f1 = 0.0

    return {
        "true_positives": true_positives,
        "total_expected": total_expected,
        "total_found": total_found,
        "precision": precision,
        "recall": recall,
        "f1_score": f1,
        "hallucination_rate": hallucination_rate
    }
