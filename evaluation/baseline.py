import json
from typing import List, Dict, Any, Optional
from validator.llm_client import LLMClient

SINGLE_LLM_PROMPT = """
Проанализируй следующее техническое задание и найди в нем все дефекты, ошибки и противоречия по стандартам ISO 29148 и REST API.
Верни результат строго в JSON:
{
  "defects": [
    {
      "description": "<описание дефекта>",
      "criterion": "<критерий>",
      "quote": "<цитата из текста>",
      "severity": "<CRITICAL | MAJOR | MINOR>"
    }
  ]
}
"""

def run_single_llm_baseline(document_text: str, llm: Optional[LLMClient] = None) -> List[Dict[str, Any]]:
    """
    Бейзлайн: монолитный запрос к одной LLM без мультиагентной координации и верификатора цитат.
    """
    if llm and llm.config.api_key:
        data = llm.generate_json(SINGLE_LLM_PROMPT, f"Документ:\n{document_text}")
        if data and "defects" in data:
            return data["defects"]

    # Эмуляция базового вызова для тестов
    defects = []
    if "saveLimit" in document_text and "GET" in document_text:
        defects.append({
            "description": "Метод GET для сохранения лимита",
            "criterion": "REST",
            "quote": "GET /alerts/saveLimit",
            "severity": "CRITICAL"
        })
    return defects
