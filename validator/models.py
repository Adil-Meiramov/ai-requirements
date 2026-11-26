from typing import List, Optional, Dict, Any
from typing_extensions import TypedDict
from pydantic import BaseModel, Field

class CriterionResult(BaseModel):
    criterion: str
    score: int = Field(ge=0, le=10, description="Оценка от 0 до 10")
    status: str = Field(description="PASS, WARN, FAIL")
    explanation: str
    standard_reference: Optional[str] = "ISO/IEC/IEEE 29148:2018"

class RequirementItem(BaseModel):
    id: str
    original_id: Optional[str] = None
    section: str
    text: str
    summary: str
    req_type: str = "functional"  # functional, non_functional, api_contract, data_model, process

class Defect(BaseModel):
    defect_id: str = "DEF-000"
    requirement_id: str
    severity: str = "MAJOR"  # CRITICAL, MAJOR, MINOR
    criterion: str = "Quality"
    standard_reference: str = "ISO/IEC/IEEE 29148:2018"
    quote: str = ""
    description: str = ""
    recommendation: str = ""
    proposed_fix: Optional[str] = None
    is_evidence_verified: bool = False   # Проверка подлинности цитаты в исходном тексте
    is_reasoning_verified: bool = False  # Проверка обоснованности вывода AI-судьей
    status: str = "PENDING"              # PENDING, CONFIRMED, UNCONFIRMED, DISMISSED

class Contradiction(BaseModel):
    req_a_id: str
    req_b_id: str
    quote_a: str
    quote_b: str
    description: str
    recommendation: str
    is_verified: bool = True

class RequirementValidationResult(BaseModel):
    requirement_id: str
    original_id: Optional[str] = None
    summary: str
    status: str  # PASS, WARN, FAIL
    overall_score: float
    criteria: List[CriterionResult] = []
    defects: List[Defect] = []
    bdd_scenarios: List[str] = []

class RunPassport(BaseModel):
    document_name: str
    run_date: str
    agent_version: str
    git_commit_hash: str
    primary_model: str
    secondary_model: Optional[str] = None
    consensus_mode: str = "LangGraph StateGraph Multi-Agent Consensus"

class ValidationSummary(BaseModel):
    total_requirements: int
    passed_requirements: int
    warning_requirements: int
    failed_requirements: int
    total_defects: int
    confirmed_defects_count: int
    unconfirmed_defects_count: int
    critical_defects: int
    major_defects: int
    minor_defects: int
    defect_density: float # Дефектов на требование
    rqi_score: float      # Нормализованный индекс качества (0-100%)
    verdict: str          # "REJECTED (NOT READY FOR DEV)", "CONDITIONAL PASS", "APPROVED"
    go_no_go_reasoning: str
    top_priority_fixes: List[str]

class FullReport(BaseModel):
    passport: RunPassport
    registry: List[RequirementItem]
    item_results: List[RequirementValidationResult]
    contradictions: List[Contradiction] = []
    systemic_defects: List[Defect] = []
    unconfirmed_defects: List[Defect] = []
    summary: ValidationSummary

# LangGraph State
class AgentState(TypedDict):
    doc_path: str
    doc_name: str
    raw_text: str
    requirements: List[Dict[str, Any]]
    extraction_valid: bool
    extraction_retries: int
    
    # Статусы выполнения стадий пайплайна
    extraction_status: str  # SUCCESS, PARTIAL, FAILED
    quality_status: str     # SUCCESS, FAILED
    logic_status: str       # SUCCESS, FAILED
    domain_status: str      # SUCCESS, FAILED
    judge_status: str       # SUCCESS, UNVERIFIED, FAILED
    
    # Результаты параллельных агентов
    quality_results: List[Dict[str, Any]]
    logic_results: Dict[str, Any]
    domain_results: List[Dict[str, Any]]
    
    # Верификация
    raw_defects: List[Dict[str, Any]]
    evidence_checked_defects: List[Dict[str, Any]]
    judge_decisions: List[Dict[str, Any]]
    judge_retries: int
    
    # Финальные артефакты
    confirmed_defects: List[Dict[str, Any]]
    unconfirmed_defects: List[Dict[str, Any]]
    contradictions: List[Dict[str, Any]]
    summary: Optional[Dict[str, Any]]
    full_report: Optional[Dict[str, Any]]
