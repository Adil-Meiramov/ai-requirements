from typing import List, Dict, Any, Optional
from .models import ValidationSummary

def calculate_scoring(
    requirements: List[Dict[str, Any]],
    confirmed_defects: List[Dict[str, Any]],
    unconfirmed_defects: List[Dict[str, Any]],
    contradictions: List[Dict[str, Any]],
    is_complete_coverage: bool = True,
    agent_statuses: Optional[Dict[str, str]] = None
) -> ValidationSummary:
    total_reqs = len(requirements)
    
    # Защита от деления на ноль при пустом документе
    if total_reqs == 0:
        return ValidationSummary(
            total_requirements=0,
            passed_requirements=0,
            warning_requirements=0,
            failed_requirements=0,
            total_defects=0,
            confirmed_defects_count=0,
            unconfirmed_defects_count=0,
            critical_defects=0,
            major_defects=0,
            minor_defects=0,
            defect_density=0.0,
            rqi_score=0.0,
            verdict="INCOMPLETE / ПУСТОЙ ДОКУМЕНТ",
            go_no_go_reasoning="Документ не содержит извлекаемых требований (N = 0). Проверка невозможна.",
            top_priority_fixes=["Предоставить непустой документ со спецификацией требований."]
        )

    crit_count = sum(1 for d in confirmed_defects if d.get("severity") == "CRITICAL")
    major_count = sum(1 for d in confirmed_defects if d.get("severity") == "MAJOR")
    minor_count = sum(1 for d in confirmed_defects if d.get("severity") == "MINOR")

    # Считаем требования со статусами
    crit_req_ids = {d.get("requirement_id") for d in confirmed_defects if d.get("severity") == "CRITICAL"}
    defective_req_ids = {d.get("requirement_id") for d in confirmed_defects}
    
    failed_reqs = len(crit_req_ids)
    warning_reqs = len(defective_req_ids - crit_req_ids)
    passed_reqs = max(0, total_reqs - (failed_reqs + warning_reqs))

    # Справедливая нормализованная формула RQI (с учётом размера спецификации N)
    # Штрафные веса: Critical = 15, Major = 6, Minor = 2
    # Максимальный базовый штраф нормируется на 15 * total_reqs
    weighted_defect_points = (crit_count * 15.0) + (major_count * 6.0) + (minor_count * 2.0)
    max_possible_points = 15.0 * total_reqs

    penalty_ratio = min(1.0, weighted_defect_points / max_possible_points)
    rqi = round(max(0.0, (1.0 - penalty_ratio) * 100.0), 1)
    defect_density = round(len(confirmed_defects) / total_reqs, 2)

    # Проверка статусов агентов: если хотя бы один этап не SUCCESS, запрещаем READY
    has_degraded_stage = False
    degraded_details = []
    if agent_statuses:
        for stage, status in agent_statuses.items():
            if status != "SUCCESS":
                has_degraded_stage = True
                degraded_details.append(f"{stage}: {status}")

    # 4 статуса допуска к разработке (Quality Gate):
    # 1. INCOMPLETE: проверка не завершена или сорвана
    # 2. REJECTED: есть критические ошибки или подтвержденные противоречия
    # 3. CONDITIONAL: критических ошибок нет, но есть замечания или непроверенные этапы
    # 4. READY: полное покрытие, все агенты отработали со статусом SUCCESS, 0 критических ошибок, RQI >= 80%
    if not is_complete_coverage or has_degraded_stage:
        verdict = "INCOMPLETE / ПРОВЕРКА НЕ ЗАВЕРШЕНА"
        reasoning = (
            f"Проверка выполнена не полностью или один из агентов завершился с ошибкой/без LLM "
            f"({', '.join(degraded_details) if degraded_details else 'неполное покрытие'}). "
            "Статус READY заблокирован Quality Gate до успешного выполнения всех обязательных стадий."
        )
    elif crit_count > 0 or len(contradictions) > 0:
        verdict = "REJECTED / НЕ ГОТОВО К РАЗРАБОТКЕ (БЛОКЕР)"
        reasoning = (
            f"Спецификация содержит {crit_count} подтверждённых критических дефектов и "
            f"{len(contradictions)} блокирующих противоречий. Плотность дефектов: {defect_density} на требование. "
            "Передача в разработку заблокирована."
        )
    elif rqi < 80.0 or major_count > 0:
        verdict = "CONDITIONAL / ТРЕБУЕТСЯ УСТРАНЕНИЕ ЗАМЕЧАНИЙ"
        reasoning = (
            f"Критических блокеров нет, однако обнаружено {major_count} существенных дефектов (RQI: {rqi}%). "
            "Рекомендуется устранить замечания до планирования спринта."
        )
    else:
        verdict = "READY / ГОТОВО К РАЗРАБОТКЕ И ТЕСТИРОВАНИЮ"
        reasoning = f"Спецификация высокого качества (RQI: {rqi}%), 0 критических дефектов, полное покрытие стандартов ISO 29148 и IEEE 830."

    # Топ приоритетных правок
    top_fixes = []
    for d in sorted(confirmed_defects, key=lambda x: (0 if x.get("severity")=="CRITICAL" else 1, x.get("requirement_id", ""))):
        rec = d.get("recommendation", "")
        crit = d.get("criterion", "")
        if rec and f"[{crit}] {rec}" not in top_fixes:
            top_fixes.append(f"[{crit}] {rec}")
        if len(top_fixes) >= 5:
            break

    return ValidationSummary(
        total_requirements=total_reqs,
        passed_requirements=passed_reqs,
        warning_requirements=warning_reqs,
        failed_requirements=failed_reqs,
        total_defects=len(confirmed_defects) + len(unconfirmed_defects),
        confirmed_defects_count=len(confirmed_defects),
        unconfirmed_defects_count=len(unconfirmed_defects),
        critical_defects=crit_count,
        major_defects=major_count,
        minor_defects=minor_count,
        defect_density=defect_density,
        rqi_score=rqi,
        verdict=verdict,
        go_no_go_reasoning=reasoning,
        top_priority_fixes=top_fixes
    )
