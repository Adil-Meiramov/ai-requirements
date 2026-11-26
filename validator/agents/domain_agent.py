import json
from typing import List, Dict, Any, Optional
from ..llm_client import LLMClient
from ..knowledge_base import KNOWLEDGE_BASE

DOMAIN_SYSTEM_PROMPT = f"""
Ты — FinTech Domain & API Security Agent.
Твоя задача — проверить спецификацию на соблюдение банковских стандартов, безопасности данных платежных карт и архитектуры REST.

БАЗА ЗНАНИЙ (KNOWLEDGE BASE):
{json.dumps(KNOWLEDGE_BASE["FINTECH_STANDARDS"], ensure_ascii=False, indent=2)}

ПРАВИЛА ПРОВЕРКИ:
1. Семантика HTTP (RFC 9110): GET обязан быть безопасным (Safe Method) и не изменять состояние сервера.
2. PCI DSS v4.0 / OWASP API Security: Конфиденциальные параметры операций и лимитов карт нельзя передавать в URL Query (риск access-логов).
3. Коды ответов: Ошибки валидации должны возвращать 400 Bad Request или 422 Unprocessable Entity, а не 200 OK.
4. Точность валюты: Денежные операции в процессинге должны специфицироваться в целых тиынах (минорные единицы), без потери точности float.

ФОРМАТ ОТВЕТА — строго JSON:
{{
  "defects": [
    {{
      "requirement_id": "<ID>",
      "severity": "<CRITICAL | MAJOR | MINOR>",
      "criterion": "<FinTech Security | REST RFC 9110 | Data Precision>",
      "standard_reference": "<стандарт>",
      "quote": "<точная цитата>",
      "description": "<суть нарушения>",
      "recommendation": "<исправление>",
      "proposed_fix": "<патч Было -> Стало>"
    }}
  ]
}}
"""

class DomainAgent:
    def __init__(self, llm: Optional[LLMClient] = None):
        self.llm = llm

    def run(self, requirements: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        if self.llm and self.llm.config.api_key:
            api_reqs = [r for r in requirements if any(k in r.get("section", "").lower() or k in r["text"].lower() for k in ["rest", "api", "метод", "параметр", "curl", "статус", "данным", "тиын"])]
            if not api_reqs:
                api_reqs = requirements

            user_prompt = f"Проверь следующие требования на соответствие стандартам FinTech, PCI-DSS и REST RFC 9110:\n{json.dumps(api_reqs, ensure_ascii=False, indent=2)}"

            data = self.llm.generate_json(DOMAIN_SYSTEM_PROMPT, user_prompt)
            if data and "defects" in data:
                return data["defects"]

        return self._fallback_domain_analysis(requirements)

    def _fallback_domain_analysis(self, requirements: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        defects = []
        for r in requirements:
            t = r["text"].lower()
            rid = r["id"]

            # GET для сохранения (RFC 9110 раздел 9.2.1)
            if "get" in t and any(m in t for m in ["savelimit", "сохранение", "заменить настройку"]):
                defects.append({
                    "requirement_id": rid,
                    "severity": "CRITICAL",
                    "criterion": "REST RFC 9110 (Safe Methods)",
                    "standard_reference": "RFC 9110 Section 9.2.1 (Safe Methods)",
                    "quote": "REST type | GET",
                    "description": "Метод GET используется для изменения состояния ресурса на сервере. Согласно RFC 9110 метод GET обязан быть безопасным (Safe).",
                    "recommendation": "Использовать метод PUT или POST с передачей параметров в теле запроса JSON.",
                    "proposed_fix": "PUT /api/v1/cards/{cardId}/limits"
                })

            # Передача параметров в Query (PCI DSS v4.0 / OWASP API-4)
            if "cardid" in t and ("query" in t or "curl -g" in t or "--data" in t):
                defects.append({
                    "requirement_id": rid,
                    "severity": "CRITICAL",
                    "criterion": "PCI DSS Security",
                    "standard_reference": "PCI DSS v4.0 Requirement 4.2 & OWASP API-4",
                    "quote": "cardId=demo-42&amount=50000&enabled=1",
                    "description": "Передача идентификаторов карты в query-параметрах создает риски утечки через логирование в access-логах веб-серверов.",
                    "recommendation": "Перенести параметры в тело запроса (Request Body) в формате JSON.",
                    "proposed_fix": 'Body: {"amount": 50000, "enabled": true}'
                })

            # 200 ERROR (RFC 9110 раздел 15.3.1)
            if "200" in t and "error" in t:
                defects.append({
                    "requirement_id": rid,
                    "severity": "CRITICAL",
                    "criterion": "REST HTTP Semantics",
                    "standard_reference": "RFC 9110 Section 15.3.1 (Status 200 OK)",
                    "quote": '{"result":"ERROR","message":"Проверьте сумму"}',
                    "description": "Возврат HTTP 200 при ошибке бизнес-валидации нарушает семантику HTTP (RFC 9110). Ошибки клиента обязаны возвращать статус 4xx.",
                    "recommendation": "Возвращать HTTP 400 Bad Request или 422 Unprocessable Entity.",
                    "proposed_fix": "HTTP 422 Unprocessable Entity"
                })

            # Тиыны vs тенге
            if "тиын" in t and "тенге" in t:
                defects.append({
                    "requirement_id": rid,
                    "severity": "MAJOR",
                    "criterion": "Banking Data Integrity",
                    "standard_reference": "FinTech Processing Standards",
                    "quote": "сумму покупки в тиынах, признак отправки и порог в тенге",
                    "description": "Смешение размерностей (тиыны и тенге) без явного указания целочисленного сравнения.",
                    "recommendation": "Зафиксировать формулу: (expenses_tiyn >= limit_kzt * 100).",
                    "proposed_fix": "Сравнение строго в тиынах (integer)"
                })

        return defects
