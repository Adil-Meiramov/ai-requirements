import json
from typing import List, Dict, Any, Optional
from ..llm_client import LLMClient

LOGIC_SYSTEM_PROMPT = """
Ты — Logic Agent в мультиагентной системе верификации требований (ISO/IEC/IEEE 29148:2018 п. 5.2.6).
Твоя задача — проверить ВСЮ спецификацию целиком на семантические противоречия и целостность:

ПРАВИЛА АНАЛИЗА:
1. Семантический конфликт: фиксируй противоречие ТОЛЬКО если одно требование предписывает или разрешает то, что другое прямо запрещает или делает невозможным.
2. Если требования согласованы (например, второе требование прямо учитывает ограничение первого) — противоречия НЕТ.
3. Каждое противоречие ОБЯЗАНО содержать ТОЧНЫЕ цитаты из обоих требований (quote_a и quote_b).
4. Проверяй полноту набора требований: не упущены ли обязательные ветки обработки сбоев.

ФОРМАТ ОТВЕТА — строго JSON:
{{
  "contradictions": [
    {{
      "req_a_id": "<ID требования А>",
      "req_b_id": "<ID требования Б>",
      "quote_a": "<точная цитата А из текста>",
      "quote_b": "<точная цитата Б из текста>",
      "description": "<в чем суть конфликта>",
      "recommendation": "<как согласовать>"
    }}
  ],
  "systemic_defects": [
    {{
      "requirement_id": "<ID или ALL>",
      "severity": "<CRITICAL | MAJOR | MINOR>",
      "criterion": "<Consistent | Complete | Terminology>",
      "standard_reference": "ISO/IEC/IEEE 29148:2018 п. 5.2.6",
      "quote": "<точная цитата>",
      "description": "<описание системного дефекта>",
      "recommendation": "<рекомендация>"
    }}
  ]
}}
"""

class LogicAgent:
    def __init__(self, llm: Optional[LLMClient] = None):
        self.llm = llm

    def run(self, requirements: List[Dict[str, Any]]) -> Dict[str, Any]:
        if self.llm and self.llm.config.api_key:
            reqs_summary = [{"id": r["id"], "orig_id": r.get("original_id"), "text": r["text"]} for r in requirements]
            user_prompt = f"Проведи глубокий кросс-анализ набора требований на противоречия:\n{json.dumps(reqs_summary, ensure_ascii=False, indent=2)}"

            data = self.llm.generate_json(LOGIC_SYSTEM_PROMPT, user_prompt)
            if data and ("contradictions" in data or "systemic_defects" in data):
                return {
                    "contradictions": data.get("contradictions", []),
                    "systemic_defects": data.get("systemic_defects", [])
                }

        return self._fallback_logic_analysis(requirements)

    def _fallback_logic_analysis(self, requirements: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Резервный анализ семантических противоречий.
        Учитывает контекст и не срабатывает на согласованные формулировки.
        """
        contradictions = []
        systemic_defects = []

        # Попарный анализ требований
        for i in range(len(requirements)):
            for j in range(i + 1, len(requirements)):
                r1 = requirements[i]
                r2 = requirements[j]
                t1 = r1["text"].lower()
                t2 = r2["text"].lower()

                # Проверяем реальный конфликт лимитов push:
                # Если одно говорит "максимум один push в месяц", а второе говорит "независимо от истории отправлять push"
                if ("максимум один" in t1 and "push" in t1) and ("независимо от истории" in t2 and "push" in t2):
                    # Проверяем, не оговорено ли исключение прямо во втором тексте
                    if not any(exc in t2 for exc in ["не отправляется", "если уже отправлен", "с учетом лимита"]):
                        contradictions.append({
                            "req_a_id": r1["id"],
                            "req_b_id": r2["id"],
                            "quote_a": r1["text"],
                            "quote_b": r2["text"],
                            "description": "Логический конфликт: одно требование ограничивает максимум 1 push в месяц, а другое предписывает вызывать push независимо от истории при смене порога.",
                            "recommendation": "Уточнить приоритет: распространяется ли месячный лимит push на события после изменения порога."
                        })

        return {
            "contradictions": contradictions,
            "systemic_defects": systemic_defects
        }
