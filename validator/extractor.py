import re
import json
from typing import List, Dict, Any, Tuple, Optional
from .models import RequirementItem
from .llm_client import LLMClient

EXTRACTOR_SYSTEM_PROMPT = """
Ты — AI Requirement Extractor.
Твоя задача — извлечь из переданного текста технического задания ВСЕ атомарные требования в виде структурированного JSON.

ПРАВИЛА ИЗВЛЕЧЕНИЯ:
1. Извлекай ВСЕ требования: функциональные (Ф-1, Ф-2...), нефункциональные (SLA, время), контракты API, структуры данных, бизнес-логику.
2. Сохраняй исходный номер из документа, если он есть (например, Ф-1, Ф-2, HTTP-200). Если номера нет, оставляй null.
3. Сохраняй ТОЧНЫЙ исходный текст цитаты без искажений.
4. Привязывай требование к разделу документа, в котором оно находится.

ФОРМАТ ОТВЕТА — строго JSON:
{{
  "requirements": [
    {{
      "original_id": "<Ф-1 или null>",
      "section": "<название раздела>",
      "text": "<точный текст требования из документа>",
      "summary": "<краткая формулировка>",
      "req_type": "<functional | non_functional | api_contract | data_model | process>"
    }}
  ]
}}
"""

def extract_requirements(doc_text: str, llm: Optional[LLMClient] = None) -> List[RequirementItem]:
    """
    Интеллектуальное извлечение требований (AI LLM + гибридный парсер).
    Поддерживает документы любого размера.
    """
    if llm and llm.config.api_key:
        data = llm.generate_json(EXTRACTOR_SYSTEM_PROMPT, f"Извлеки требования из текста документа:\n{doc_text}")
        if data and "requirements" in data and len(data["requirements"]) >= 1:
            items = []
            for i, r in enumerate(data["requirements"]):
                items.append(RequirementItem(
                    id=f"REQ-{i+1:03d}",
                    original_id=r.get("original_id"),
                    section=r.get("section", "Общие требования"),
                    text=r.get("text", ""),
                    summary=r.get("summary", r.get("text", "")[:80]),
                    req_type=r.get("req_type", "functional")
                ))
            return items

    # Гибридный структурный парсер
    return _structural_parse(doc_text)

def validate_extraction(requirements: List[RequirementItem], doc_text: str) -> Tuple[bool, List[str]]:
    """
    Extraction Validator:
    Проверяет полноту извлечения, уникальность ID, отсутствие пустых элементов
    и строгое соответствие исходному документу (без домысливания/галлюцинаций).
    """
    issues = []
    
    # 1. Документ должен содержать хотя бы 1 требование
    if not requirements or len(requirements) == 0:
        issues.append("Не удалось извлечь ни одного требования из документа.")
        return False, issues

    # 2. Проверка уникальности ID
    ids = [r.id for r in requirements]
    if len(ids) != len(set(ids)):
        issues.append("Обнаружены неуникальные идентификаторы требований.")

    # 3. Проверка на пустые требования или слишком короткий текст
    for r in requirements:
        clean_text = (r.text or "").strip()
        if len(clean_text) < 5:
            issues.append(f"Требование {r.id} пустое или содержит слишком мало текста (менее 5 символов).")

    # 4. Проверка достоверности текста (полный текст требования обязан присутствовать в оригинале)
    clean_orig = re.sub(r'[\s\W_]+', ' ', doc_text.lower()).strip()
    for r in requirements:
        clean_req = re.sub(r'[\s\W_]+', ' ', (r.text or "").lower()).strip()
        if not clean_req:
            continue
            
        if "..." in r.text or "…" in r.text:
            parts = [re.sub(r'[\s\W_]+', ' ', p.lower()).strip() for p in re.split(r'\.\.\.|…', r.text) if p.strip()]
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
                issues.append(f"Требование {r.id} содержит фрагменты, отсутствующие в оригинале документа.")
        else:
            if clean_req not in clean_orig:
                issues.append(f"Требование {r.id} содержит вымышленный или изменённый текст, отсутствующий в оригинале документа.")

    # 5. Проверка полноты извлечения (поиск пропущенных пунктов/требований)
    # Выделяем строки и предложения, имеющие признаки требований
    sentences = [s.strip() for s in re.split(r'[\n\r]+|[.!?]\s+', doc_text) if len(s.strip()) > 15]
    req_sentences = [
        s for s in sentences 
        if any(kw in s.lower() for kw in ["долж", "обязан", "следует", "shall", "must", "требу", "систем", "сервис", "пользовател", "api", "http"])
    ]
    if req_sentences:
        all_req_text = " ".join([re.sub(r'[\s\W_]+', ' ', (r.text or "").lower()) for r in requirements])
        missed = []
        for s in req_sentences:
            s_clean = re.sub(r'[\s\W_]+', ' ', s.lower()).strip()
            if s_clean and s_clean not in all_req_text:
                missed.append(s[:50])
        if missed and len(requirements) < len(req_sentences):
            issues.append(f"Неполное извлечение требований: пропущено пунктов из оригинала: {len(missed)} (например: '{missed[0]}...').")

    is_valid = len(issues) == 0
    return is_valid, issues

def _structural_parse(doc_text: str) -> List[RequirementItem]:
    """
    Надёжный синтаксический парсер Markdown / текста ТЗ.
    Нарезает по заголовкам, явным маркерам (Ф-1, Ф-2, 1., 2.), таблицам и блокам API.
    """
    items: List[RequirementItem] = []
    current_section = "Общие положения"
    lines = doc_text.splitlines()
    
    i = 0
    counter = 1
    header_pattern = re.compile(r'^(#{1,4})\s+(.+)$')

    while i < len(lines):
        line = lines[i].strip()
        if not line:
            i += 1
            continue

        h_match = header_pattern.match(line)
        if h_match:
            current_section = h_match.group(2).strip()
            i += 1
            continue

        # Поиск функциональных требований (* **Ф-1.** ...)
        f_match = re.match(r'^\s*[\*\-]?\s*\**([ФF]\-?\d+[\.\:]?)\**\s*(.+)$', line, re.IGNORECASE)
        if f_match:
            orig_id = f_match.group(1).rstrip('.:')
            text = f_match.group(2).strip()
            j = i + 1
            while j < len(lines) and lines[j].strip() and not lines[j].strip().startswith(('*', '-', '#')):
                text += " " + lines[j].strip()
                j += 1
            i = j
            items.append(RequirementItem(
                id=f"REQ-{counter:03d}",
                original_id=orig_id,
                section=current_section,
                text=text,
                summary=text[:100] + ("..." if len(text) > 100 else ""),
                req_type="functional"
            ))
            counter += 1
            continue

        # Нефункциональные, данные, интеграция
        if any(keyword in current_section.lower() for keyword in ["нефункциональные", "данным", "интеграции", "дизайн", "bpmn", "sequence", "тестированию"]):
            block_lines = [line]
            j = i + 1
            while j < len(lines) and not lines[j].strip().startswith('#'):
                if lines[j].strip():
                    block_lines.append(lines[j].strip())
                j += 1
            i = j
            block_text = " ".join(block_lines)

            req_type = "non_functional" if "нефункциональные" in current_section.lower() else \
                       "data_model" if "данным" in current_section.lower() else "process"
            orig_id = "НФТ" if req_type == "non_functional" else ("DATA" if req_type == "data_model" else None)

            items.append(RequirementItem(
                id=f"REQ-{counter:03d}",
                original_id=orig_id,
                section=current_section,
                text=block_text,
                summary=f"[{current_section}] {block_text[:80]}...",
                req_type=req_type
            ))
            counter += 1
            continue

        # Блоки REST API
        if any(w in current_section.lower() for w in ["rest", "параметры", "логика", "ответ", "статусы"]):
            num_match = re.match(r'^(\d+)[\.\)]\s+(.+)$', line)
            if num_match:
                orig_id = f"API-LOGIC-{num_match.group(1)}"
                text = num_match.group(2).strip()
                items.append(RequirementItem(
                    id=f"REQ-{counter:03d}",
                    original_id=orig_id,
                    section=current_section,
                    text=text,
                    summary=f"Логика API: {text[:80]}",
                    req_type="api_contract"
                ))
                counter += 1
                i += 1
                continue

            if any(k in line.lower() for k in ["rest type", "request url", "curl", "content-type", "request body", "query-параметры"]):
                block_lines = [line]
                j = i + 1
                while j < len(lines) and not lines[j].strip().startswith('#') and j - i < 15:
                    if lines[j].strip():
                        block_lines.append(lines[j].strip())
                    j += 1
                i = j
                block_text = "\n".join(block_lines)
                items.append(RequirementItem(
                    id=f"REQ-{counter:03d}",
                    original_id="API-SPEC",
                    section=current_section,
                    text=block_text,
                    summary=f"Спецификация API: {line[:60]}",
                    req_type="api_contract"
                ))
                counter += 1
                continue

            status_match = re.match(r'^\**(\d{3})\.?\**\s*(.*)$', line)
            if status_match and "статус" in current_section.lower():
                code = status_match.group(1)
                desc = status_match.group(2)
                block_lines = [line]
                j = i + 1
                while j < len(lines) and not re.match(r'^\**(\d{3})\.?\**', lines[j].strip()) and not lines[j].strip().startswith('#'):
                    if lines[j].strip():
                        block_lines.append(lines[j].strip())
                    j += 1
                i = j
                block_text = "\n".join(block_lines)
                items.append(RequirementItem(
                    id=f"REQ-{counter:03d}",
                    original_id=f"HTTP-{code}",
                    section=current_section,
                    text=block_text,
                    summary=f"HTTP Статус {code}: {desc[:60]}",
                    req_type="api_contract"
                ))
                counter += 1
                continue

        i += 1

    # Резервная нарезка по абзацам, если текст не содержит стандартных секций
    if len(items) == 0:
        paragraphs = [p.strip() for p in doc_text.split("\n\n") if len(p.strip()) > 15 and not p.strip().startswith('#')]
        for idx, p in enumerate(paragraphs):
            items.append(RequirementItem(
                id=f"REQ-{idx+1:03d}",
                original_id=f"P-{idx+1}",
                section="Общие требования",
                text=p,
                summary=p[:80] + "...",
                req_type="functional"
            ))

    return items
