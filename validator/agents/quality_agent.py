import json
from typing import List, Dict, Any, Optional
from ..llm_client import LLMClient
from ..knowledge_base import KNOWLEDGE_BASE

QUALITY_SYSTEM_PROMPT = f"""
Ты — Quality Agent в мультиагентной системе верификации требований (ISO/IEC/IEEE 29148:2018 и IEEE Std 830-1998).
Твоя задача — проверить качество формулировок каждого отдельного требования.

БАЗА ЗНАНИЙ (KNOWLEDGE BASE):
{json.dumps(KNOWLEDGE_BASE["ISO_29148"], ensure_ascii=False, indent=2)}

ПРАВИЛА АНАЛИЗА:
1. Проверяй однозначность (Unambiguous), проверяемость (Verifiable), полноту (Complete) и осуществимость (Feasible).
2. Для каждого найденного дефекта приводи ТОЧНУЮ цитату из текста требования.
3. Указывай пункт стандарта (например, ISO/IEC/IEEE 29148:2018 п. 5.2.5).
4. Не придумывай несуществующие дефекты.

ФОРМАТ ОТВЕТА — строго JSON:
{{
  "defects": [
    {{
      "requirement_id": "<ID>",
      "severity": "<CRITICAL | MAJOR | MINOR>",
      "criterion": "<Unambiguous | Verifiable | Complete | Feasible>",
      "standard_reference": "<пункт стандарта>",
      "quote": "<точная цитата из текста>",
      "description": "<в чем суть проблемы>",
      "recommendation": "<конкретная рекомендация>"
    }}
  ]
}}
"""

class QualityAgent:
    def __init__(self, llm: Optional[LLMClient] = None):
        self.llm = llm

    def run(self, requirements: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        if not self.llm or not self.llm.config.api_key:
            return self._fallback_quality_analysis(requirements)

        reqs_payload = [{"id": r["id"], "text": r["text"], "section": r.get("section", "")} for r in requirements]
        user_prompt = f"Проведи аудит следующих требований по стандартам ISO 29148:\n{json.dumps(reqs_payload, ensure_ascii=False, indent=2)}"
        
        data = self.llm.generate_json(QUALITY_SYSTEM_PROMPT, user_prompt)
        if data and "defects" in data:
            return data["defects"]

        return self._fallback_quality_analysis(requirements)

    def _fallback_quality_analysis(self, requirements: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Автономный анализ на базе универсальных правил Knowledge Base."""
        defects = []
        for r in requirements:
            t = r["text"].lower()
            rid = r["id"]

            # Проверка на заглушки и неполноту
            for stub in ["заполняется", "tbd", "todo", "уточнить", "не заполнен", "to be determined"]:
                if stub in t:
                    # Извлекаем контекст вокруг заглушки для точной цитаты
                    idx = t.find(stub)
                    start = max(0, idx - 20)
                    end = min(len(r["text"]), idx + len(stub) + 40)
                    quote = r["text"][start:end].strip()
                    defects.append({
                        "requirement_id": rid,
                        "severity": "MAJOR",
                        "criterion": "Complete",
                        "standard_reference": "ISO/IEC/IEEE 29148:2018 п. 5.2.5 (Completeness)",
                        "quote": quote or r["text"][:80],
                        "description": f"Требование содержит маркер незавершённости/заглушку ('{stub}') вместо конкретного правила.",
                        "recommendation": "Удалить заглушки и сформулировать исчерпывающее требование."
                    })
                    break

            # Проверка на субъективные/неизмеримые слова (без явных числовых критериев)
            subjective_words = [
                "быстро", "мгновенно", "удобно", "интуитивно", "понятно", 
                "при необходимости", "как можно скорее", "своевременно", "оптимально"
            ]
            for word in subjective_words:
                if word in t:
                    # Ищем фрагмент предложения с субъективным словом
                    idx = t.find(word)
                    start = max(0, idx - 15)
                    end = min(len(r["text"]), idx + len(word) + 30)
                    quote = r["text"][start:end].strip()
                    defects.append({
                        "requirement_id": rid,
                        "severity": "MAJOR",
                        "criterion": "Verifiable",
                        "standard_reference": "ISO/IEC/IEEE 29148:2018 п. 5.2.5 (Verifiability)",
                        "quote": quote or r["text"][:80],
                        "description": f"Использовано качественное/субъективное определение ('{word}') без объективной метрики приемки.",
                        "recommendation": "Заменить субъективную оценку на измеримый критерий приемки (SLA, секунды, процентиль, числовой порог)."
                    })
                    break

            # Универсальная проверка на отсутствие обработки исключений/краевых условий в финансовых операциях
            if any(fin_kw in t for fin_kw in ["баланс", "платеж", "транзакц", "списание", "перевод", "возврат"]):
                if not any(safe_kw in t for safe_kw in ["ошибк", "отказ", "таймаут", "идемпотент", "период", "компенсац", "roll"]):
                    # Если финансовая логика описана без обработки сбоев
                    defects.append({
                        "requirement_id": rid,
                        "severity": "MAJOR",
                        "criterion": "Complete",
                        "standard_reference": "ISO/IEC/IEEE 29148:2018 п. 5.2.5 (Completeness)",
                        "quote": r["text"][:80],
                        "description": "Финансовая операция не содержит описания негативных сценариев, обработки сбоев или таймаутов.",
                        "recommendation": "Описать поведение системы при отказе внешней системы, таймауте и процедуру компенсации."
                    })

        return defects
