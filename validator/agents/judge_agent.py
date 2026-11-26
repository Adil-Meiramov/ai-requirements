import json
from typing import List, Dict, Any, Optional
from ..llm_client import LLMClient
from ..evidence import validate_contradiction_evidence

JUDGE_SYSTEM_PROMPT = """
Ты — AI Judge (Верховный арбитр качества требований).
Твоя задача — строго и независимо оценить дефекты и противоречия, предложенные специализированными агентами.

ПРАВИЛА АРБИТРАЖА:
1. Запрещено переписывать или выдумывать цитаты. Ты оцениваешь уже проверенные цитаты.
2. Проверка обоснованности: подтверждает ли процитированный текст заявленный дефект?
3. Отклоняй дефекты (decision: DISMISSED), если:
   - цитата вырвана из контекста и смысл требования не нарушен;
   - дефект надуман или является субъективным мнением без опоры на стандарты;
   - доказательства не подтверждены.
4. Подтверждай дефекты (decision: CONFIRMED) только при наличии реального нарушения стандартов ISO 29148, IEEE 830 или RFC 9110 / PCI DSS.
5. Для противоречий: подтверждай только реальный неразрешимый логический конфликт между требованиями.

ФОРМАТ ОТВЕТА — строго JSON:
{{
  "defect_decisions": [
    {{
      "defect_id": "<ID дефекта>",
      "decision": "<CONFIRMED | DISMISSED>",
      "reason": "<краткое обоснование решения арбитра>"
    }}
  ],
  "contradiction_decisions": [
    {{
      "index": <индекс от 0>,
      "decision": "<CONFIRMED | DISMISSED>",
      "reason": "<обоснование>"
    }}
  ]
}}
"""

class JudgeAgent:
    def __init__(self, llm: Optional[LLMClient] = None):
        self.llm = llm

    def arbitrate(
        self,
        defects: List[Dict[str, Any]],
        contradictions: List[Dict[str, Any]],
        original_text: str,
        valid_requirement_ids: Optional[set] = None
    ) -> Dict[str, Any]:
        """
        Независимый арбитраж: проверяет обоснованность каждого дефекта и противоречия.
        Поддерживает 3 статуса:
        - CONFIRMED: дефект подтверждён и обоснован арбитром.
        - DISMISSED: дефект отклонён арбитром как необоснованный.
        - UNVERIFIED: проверка смысловой обоснованности не состоялась (нет LLM или пропуск модели).
        """
        # Сначала фильтруем дефекты с подтвержденными цитатами
        verified_evidence_defects = []
        unconfirmed_defects = []

        for i, d in enumerate(defects):
            d_copy = dict(d)
            if not d_copy.get("defect_id"):
                d_copy["defect_id"] = f"DEF-{i+1:03d}"

            if d_copy.get("is_evidence_verified", False):
                verified_evidence_defects.append(d_copy)
            else:
                d_copy["status"] = "UNCONFIRMED"
                d_copy["arbitration_reason"] = "Цитата не найдена в исходном документе (галлюцинация цитаты)"
                unconfirmed_defects.append(d_copy)

        # Проверяем цитаты и существование ID для противоречий
        candidate_contradictions = []
        for c in contradictions:
            req_a = c.get("req_a_id")
            req_b = c.get("req_b_id")
            # Проверка существования обоих ID требований
            if valid_requirement_ids is not None:
                if req_a not in valid_requirement_ids or req_b not in valid_requirement_ids:
                    continue
            if validate_contradiction_evidence(c, original_text):
                candidate_contradictions.append(c)

        confirmed_defects = []
        confirmed_contradictions = []

        # Запуск LLM Judge, если есть дефекты ИЛИ противоречия
        if self.llm and self.llm.config.api_key and (verified_evidence_defects or candidate_contradictions):
            payload = {
                "defects_to_evaluate": [
                    {
                        "defect_id": d["defect_id"],
                        "requirement_id": d.get("requirement_id"),
                        "criterion": d.get("criterion"),
                        "quote": d.get("quote"),
                        "description": d.get("description")
                    }
                    for d in verified_evidence_defects
                ],
                "contradictions_to_evaluate": candidate_contradictions
            }
            user_prompt = (
                f"Контекст документа (первые 8000 симв.):\n{original_text[:8000]}\n\n"
                f"Дефекты на арбитраж:\n{json.dumps(payload, ensure_ascii=False, indent=2)}"
            )
            
            data = self.llm.generate_json(JUDGE_SYSTEM_PROMPT, user_prompt)
            if data and isinstance(data, dict):
                defect_decisions = data.get("defect_decisions", [])
                decision_map = {}
                if isinstance(defect_decisions, list):
                    for item in defect_decisions:
                        if isinstance(item, dict) and "defect_id" in item:
                            decision_map[item["defect_id"]] = item
                
                for d in verified_evidence_defects:
                    dec = decision_map.get(d["defect_id"])
                    d_copy = dict(d)
                    
                    if dec is None:
                        # Модель не вернула решение по дефекту — отправляем в UNVERIFIED
                        d_copy["status"] = "UNVERIFIED"
                        d_copy["is_reasoning_verified"] = False
                        d_copy["arbitration_reason"] = "Решение арбитра отсутствует в ответе модели (не подтверждено)"
                        unconfirmed_defects.append(d_copy)
                    elif dec.get("decision") == "CONFIRMED":
                        d_copy["status"] = "CONFIRMED"
                        d_copy["is_reasoning_verified"] = True
                        d_copy["arbitration_reason"] = dec.get("reason") or "Подтверждено арбитром"
                        confirmed_defects.append(d_copy)
                    else:
                        d_copy["status"] = "DISMISSED"
                        d_copy["is_reasoning_verified"] = False
                        d_copy["arbitration_reason"] = dec.get("reason") or "Отклонено арбитром как необоснованное"
                        unconfirmed_defects.append(d_copy)

                # Противоречия: подтверждаем ТОЛЬКО если арбитр явно вернул CONFIRMED
                raw_cnt_decisions = data.get("contradiction_decisions", [])
                cnt_decisions = {}
                if isinstance(raw_cnt_decisions, list):
                    for item in raw_cnt_decisions:
                        if isinstance(item, dict) and "index" in item:
                            cnt_decisions[item["index"]] = item
                            
                for idx, c in enumerate(candidate_contradictions):
                    c_dec = cnt_decisions.get(idx)
                    if c_dec and c_dec.get("decision") == "CONFIRMED":
                        c_copy = dict(c)
                        c_copy["is_verified"] = True
                        confirmed_contradictions.append(c_copy)

                return {
                    "confirmed_defects": self._deduplicate_defects(confirmed_defects),
                    "unconfirmed_defects": unconfirmed_defects,
                    "confirmed_contradictions": confirmed_contradictions,
                    "judge_status": "SUCCESS"
                }

        # Детерминированный fallback (если LLM недоступен):
        # Строгий запрет автоматического подтверждения!
        # Все дефекты помечаются как UNVERIFIED, так как смысловая проверка не проводилась.
        for d in verified_evidence_defects:
            d_copy = dict(d)
            d_copy["status"] = "UNVERIFIED"
            d_copy["is_reasoning_verified"] = False
            d_copy["arbitration_reason"] = "Смысловая проверка LLM не выполнялась (LLM недоступна)"
            unconfirmed_defects.append(d_copy)

        return {
            "confirmed_defects": [],
            "unconfirmed_defects": unconfirmed_defects,
            "confirmed_contradictions": [],
            "judge_status": "UNVERIFIED"
        }

    def _deduplicate_defects(self, defects: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Умная дедупликация: сохраняет разные дефекты одного требования при разных цитатах/сути."""
        seen = set()
        deduped = []
        for d in defects:
            # Ключ включает требование, цитату и критерий
            norm_quote = " ".join(d.get("quote", "").lower().split()[:6])
            key = (d.get("requirement_id"), d.get("criterion"), norm_quote)
            if key not in seen:
                seen.add(key)
                deduped.append(d)
        return deduped
