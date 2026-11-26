import subprocess
import time
from datetime import datetime
from typing import Dict, Any, List
from langgraph.graph import StateGraph, END, START

from .models import (
    AgentState, FullReport, RunPassport, RequirementItem,
    RequirementValidationResult, Defect, Contradiction
)
from .loader import load_document
from .extractor import extract_requirements, validate_extraction
from .evidence import validate_defects_evidence
from .scoring import calculate_scoring
from .llm_client import LLMClient
from .config import AppConfig
from .agents.quality_agent import QualityAgent
from .agents.logic_agent import LogicAgent
from .agents.domain_agent import DomainAgent
from .agents.judge_agent import JudgeAgent
from .generator.reporter import MarkdownReporter, HTMLReporter

def get_git_commit_hash() -> str:
    try:
        res = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True)
        return res.stdout.strip()[:8]
    except Exception:
        return "git-head"

def build_validator_graph(config: AppConfig):
    """
    Сборка StateGraph на LangGraph с РЕАЛЬНЫМ параллельным выполнением (Fan-Out / Fan-In).
    """
    primary_client = LLMClient(config.primary_llm) if config.primary_llm.api_key else None
    sec_client = LLMClient(config.secondary_llm) if (config.dual_model_enabled and config.secondary_llm.api_key) else primary_client

    quality_agent = QualityAgent(primary_client)
    logic_agent = LogicAgent(sec_client)
    domain_agent = DomainAgent(primary_client)
    judge_agent = JudgeAgent(sec_client)

    # ── УЗЕЛ 1: Document Parser ──────────────────────────────────
    def parse_document(state: AgentState) -> Dict[str, Any]:
        text = load_document(state["doc_path"])
        return {"raw_text": text}

    # ── УЗЕЛ 2: AI Requirement Extractor ─────────────────────────
    def extract_reqs_node(state: AgentState) -> Dict[str, Any]:
        req_items = extract_requirements(state["raw_text"], llm=primary_client)
        req_dicts = [r.model_dump() for r in req_items]
        return {
            "requirements": req_dicts,
            "extraction_retries": state.get("extraction_retries", 0) + 1
        }

    # ── УЗЕЛ 3: Extraction Validator ─────────────────────────────
    def extraction_validator_node(state: AgentState) -> Dict[str, Any]:
        req_items = [RequirementItem(**r) for r in state["requirements"]]
        is_valid, issues = validate_extraction(req_items, state["raw_text"])
        ext_status = "SUCCESS" if is_valid else ("PARTIAL" if len(req_items) > 0 else "FAILED")
        return {
            "extraction_valid": is_valid,
            "extraction_status": ext_status
        }

    def should_retry_extraction(state: AgentState) -> str:
        if not state["extraction_valid"] and state.get("extraction_retries", 0) < 2:
            return "extract_requirements"
        return "dispatch_agents"

    # ── УЗЕЛ 4: Диспетчер параллельных агентов (Fan-Out) ─────────
    def dispatch_agents_node(state: AgentState) -> Dict[str, Any]:
        return {}

    # ── ПАРАЛЛЕЛЬНЫЕ УЗЛЫ ────────────────────────────────────────
    def quality_agent_node(state: AgentState) -> Dict[str, Any]:
        try:
            defects = quality_agent.run(state["requirements"])
            status = "SUCCESS"
        except Exception:
            defects = []
            status = "FAILED"
        return {"quality_results": defects, "quality_status": status}

    def logic_agent_node(state: AgentState) -> Dict[str, Any]:
        try:
            logic_res = logic_agent.run(state["requirements"])
            status = "SUCCESS"
        except Exception:
            logic_res = {"contradictions": [], "systemic_defects": []}
            status = "FAILED"
        return {"logic_results": logic_res, "logic_status": status}

    def domain_agent_node(state: AgentState) -> Dict[str, Any]:
        try:
            domain_defects = domain_agent.run(state["requirements"])
            status = "SUCCESS"
        except Exception:
            domain_defects = []
            status = "FAILED"
        return {"domain_results": domain_defects, "domain_status": status}

    # ── УЗЕЛ 5: Evidence Validator (Fan-In барьер и проверка цитат)
    def evidence_validator_node(state: AgentState) -> Dict[str, Any]:
        all_raw_defects = (
            state.get("quality_results", []) +
            state.get("domain_results", []) +
            state.get("logic_results", {}).get("systemic_defects", [])
        )
        checked_defects = validate_defects_evidence(all_raw_defects, state["raw_text"])
        return {
            "raw_defects": all_raw_defects,
            "evidence_checked_defects": checked_defects
        }

    # ── УЗЕЛ 6: AI Judge (Арбитраж обоснованности и дедупликация) ─
    def judge_agent_node(state: AgentState) -> Dict[str, Any]:
        valid_ids = {r.get("id") for r in state.get("requirements", [])}
        candidate_contradictions = state.get("logic_results", {}).get("contradictions", [])
        res = judge_agent.arbitrate(
            state["evidence_checked_defects"],
            candidate_contradictions,
            state["raw_text"],
            valid_requirement_ids=valid_ids
        )
        return {
            "confirmed_defects": res.get("confirmed_defects", []),
            "unconfirmed_defects": res.get("unconfirmed_defects", []),
            "contradictions": res.get("confirmed_contradictions", []),
            "judge_status": res.get("judge_status", "SUCCESS"),
            "judge_retries": state.get("judge_retries", 0) + 1
        }

    def should_retry_judge(state: AgentState) -> str:
        # Цикл строго ограничен максимум 2 итерациями
        if state.get("judge_retries", 0) < 2 and len(state.get("unconfirmed_defects", [])) > 5:
            return "judge_agent"
        return "final_evidence_check"

    # ── УЗЕЛ 7: Final Evidence Check ─────────────────────────────
    def final_evidence_check_node(state: AgentState) -> Dict[str, Any]:
        # Финальная сегрегация подтвержденных и неподтвержденных дефектов
        confirmed = [d for d in state.get("confirmed_defects", []) if d.get("is_evidence_verified", False)]
        unconfirmed = [d for d in state.get("confirmed_defects", []) if not d.get("is_evidence_verified", False)]
        unconfirmed.extend(state.get("unconfirmed_defects", []))

        return {
            "confirmed_defects": confirmed,
            "unconfirmed_defects": unconfirmed,
            "contradictions": state.get("contradictions", [])
        }

    # ── УЗЕЛ 8: Scoring Engine ───────────────────────────────────
    def scoring_node(state: AgentState) -> Dict[str, Any]:
        statuses = {
            "extraction": state.get("extraction_status", "SUCCESS" if state.get("extraction_valid", True) else "FAILED"),
            "quality": state.get("quality_status", "SUCCESS"),
            "logic": state.get("logic_status", "SUCCESS"),
            "domain": state.get("domain_status", "SUCCESS"),
            "judge": state.get("judge_status", "SUCCESS"),
        }
        is_complete = (
            statuses["extraction"] == "SUCCESS" and 
            statuses["judge"] != "FAILED" and
            len(state["requirements"]) > 0
        )
        summary = calculate_scoring(
            state["requirements"],
            state["confirmed_defects"],
            state["unconfirmed_defects"],
            state["contradictions"],
            is_complete_coverage=is_complete,
            agent_statuses=statuses
        )
        return {"summary": summary.model_dump()}

    # ── УЗЕЛ 9: Report & Dashboard ──────────────────────────────
    def generate_report_node(state: AgentState) -> Dict[str, Any]:
        summary_obj = state["summary"]
        registry_items = [RequirementItem(**r) for r in state["requirements"]]
        
        item_results = []
        confirmed_by_req = {}
        for d in state["confirmed_defects"]:
            rid = d.get("requirement_id")
            confirmed_by_req.setdefault(rid, []).append(Defect(**d))

        iso_criteria = [
            ("Unambiguous", "Однозначность формулировки и отсутствие субъективных толкований"),
            ("Verifiable", "Проверяемость требования и наличие измеримых критериев приемки"),
            ("Complete", "Полнота спецификации условий, входных/выходных данных и реакций на сбои"),
            ("Feasible", "Реализуемость требования и соответствие доменным стандартам")
        ]

        for r in registry_items:
            req_defs = confirmed_by_req.get(r.id, [])
            status = "FAIL" if any(d.severity == "CRITICAL" for d in req_defs) else ("WARN" if req_defs else "PASS")
            
            # Полноценная оценка по каждому критерию стандарта ISO/IEC/IEEE 29148
            criteria_results = []
            for crit_name, crit_desc in iso_criteria:
                matched_defs = [d for d in req_defs if crit_name.lower() in (d.criterion or "").lower()]
                if any(d.severity == "CRITICAL" for d in matched_defs):
                    c_score = 3
                    c_status = "FAIL"
                    c_exp = matched_defs[0].description
                elif any(d.severity == "MAJOR" for d in matched_defs):
                    c_score = 6
                    c_status = "WARN"
                    c_exp = matched_defs[0].description
                elif any(d.severity == "MINOR" for d in matched_defs):
                    c_score = 8
                    c_status = "WARN"
                    c_exp = matched_defs[0].description
                else:
                    c_score = 10
                    c_status = "PASS"
                    c_exp = f"{crit_desc}: замечаний не обнаружено."
                    
                from .models import CriterionResult
                criteria_results.append(CriterionResult(
                    criterion=crit_name,
                    score=c_score,
                    status=c_status,
                    explanation=c_exp,
                    standard_reference="ISO/IEC/IEEE 29148:2018"
                ))

            overall_score = round(sum(c.score for c in criteria_results) / len(criteria_results), 1)

            item_results.append(RequirementValidationResult(
                requirement_id=r.id,
                original_id=r.original_id,
                summary=r.summary,
                status=status,
                overall_score=overall_score,
                criteria=criteria_results,
                defects=req_defs
            ))

        commit_hash = get_git_commit_hash()
        passport = RunPassport(
            document_name=state["doc_name"],
            run_date=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            agent_version="SpecGuard AI v2.2-langgraph",
            git_commit_hash=commit_hash,
            primary_model=f"{config.primary_llm.provider.upper()}:{config.primary_llm.model}",
            secondary_model=f"{config.secondary_llm.provider.upper()}:{config.secondary_llm.model}" if config.dual_model_enabled else "Single Mode",
            consensus_mode="LangGraph Parallel Fan-Out/Fan-In StateGraph"
        )

        full_rep = FullReport(
            passport=passport,
            registry=registry_items,
            item_results=item_results,
            contradictions=[Contradiction(**c) for c in state["contradictions"]],
            systemic_defects=[],
            unconfirmed_defects=[Defect(**d) for d in state["unconfirmed_defects"]],
            summary=summary_obj
        )

        return {"full_report": full_rep.model_dump()}

    # ── ПОСТРОЕНИЕ ГРАФА С НАСТОЯЩИМ FAN-OUT / FAN-IN ─────────────
    workflow = StateGraph(AgentState)

    workflow.add_node("parse_document", parse_document)
    workflow.add_node("extract_requirements", extract_reqs_node)
    workflow.add_node("validate_extraction", extraction_validator_node)
    workflow.add_node("dispatch_agents", dispatch_agents_node)
    
    # 3 параллельных агента
    workflow.add_node("quality_agent", quality_agent_node)
    workflow.add_node("logic_agent", logic_agent_node)
    workflow.add_node("domain_agent", domain_agent_node)
    
    # Fan-In барьер и проверка доказательств
    workflow.add_node("evidence_validator", evidence_validator_node)
    workflow.add_node("judge_agent", judge_agent_node)
    workflow.add_node("final_evidence_check", final_evidence_check_node)
    
    # Оценка и отчёт
    workflow.add_node("scoring_engine", scoring_node)
    workflow.add_node("generate_report", generate_report_node)

    # Ребра
    workflow.add_edge(START, "parse_document")
    workflow.add_edge("parse_document", "extract_requirements")
    workflow.add_edge("extract_requirements", "validate_extraction")

    workflow.add_conditional_edges(
        "validate_extraction",
        should_retry_extraction,
        {
            "extract_requirements": "extract_requirements",
            "dispatch_agents": "dispatch_agents"
        }
    )

    # НАСТОЯЩИЙ FAN-OUT: из диспетчера во все 3 параллельных агента одновременно
    workflow.add_edge("dispatch_agents", "quality_agent")
    workflow.add_edge("dispatch_agents", "logic_agent")
    workflow.add_edge("dispatch_agents", "domain_agent")

    # НАСТОЯЩИЙ FAN-IN: evidence_validator ожидает завершения ВСЕХ трёх агентов
    workflow.add_edge(["quality_agent", "logic_agent", "domain_agent"], "evidence_validator")

    # Переход к арбитру
    workflow.add_edge("evidence_validator", "judge_agent")

    workflow.add_conditional_edges(
        "judge_agent",
        should_retry_judge,
        {
            "judge_agent": "judge_agent",
            "final_evidence_check": "final_evidence_check"
        }
    )

    workflow.add_edge("final_evidence_check", "scoring_engine")
    workflow.add_edge("scoring_engine", "generate_report")
    workflow.add_edge("generate_report", END)

    return workflow.compile()
