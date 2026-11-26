import json
import time
from pathlib import Path
import tempfile
from rich.console import Console
from rich.table import Table

from evaluation.metrics import compute_metrics
from evaluation.baseline import run_single_llm_baseline
from validator.config import load_config
from validator.llm_client import LLMClient
from validator.graph import build_validator_graph
from validator.extractor import extract_requirements
from validator.agents.quality_agent import QualityAgent
from validator.agents.domain_agent import DomainAgent
from validator.agents.logic_agent import LogicAgent

console = Console()

def evaluate_all():
    console.print("\n[bold cyan]🔬 Запуск эталонного бенчмарка Evaluation Framework[/bold cyan]")
    console.print("[dim]Сравнение 3 подходов в строго одинаковых условиях на одинаковых входных текстах[/dim]\n")

    config = load_config()
    client = LLMClient(config.primary_llm) if config.primary_llm.api_key else None
    graph_app = build_validator_graph(config)

    datasets_dir = Path(__file__).parent / "datasets"
    ground_truth_path = Path(__file__).parent / "ground_truth.json"

    with open(ground_truth_path, "r", encoding="utf-8") as f:
        ground_truth = json.load(f)

    approaches = [
        "1. Single LLM Prompt (Baseline)",
        "2. Multi-Agent (No Judge / No Evidence)",
        "3. SpecGuard (Full LangGraph + Judge + Evidence)"
    ]

    results_table = Table(title="Результаты бенчмарка архитектурных подходов", border_style="cyan")
    results_table.add_column("Архитектурный подход", style="bold")
    results_table.add_column("Precision", justify="center")
    results_table.add_column("Recall", justify="center")
    results_table.add_column("F1-Score", justify="center", style="green")
    results_table.add_column("Hallucination Rate", justify="center", style="red")
    results_table.add_column("Время (сек)", justify="center")

    for app_idx, approach_name in enumerate(approaches):
        all_precisions = []
        all_recalls = []
        all_f1s = []
        all_hallucinations = []
        t0 = time.time()

        for ds_file in sorted(datasets_dir.glob("*.json")):
            ds_key = ds_file.stem
            with open(ds_file, "r", encoding="utf-8") as f:
                ds = json.load(f)
            
            # ЧИСТЫЙ текст документа (не JSON-конверт!)
            doc_text = ds["document_text"]
            expected = ground_truth.get(ds_key, {}).get("defects", [])

            if app_idx == 0:
                # 1. Single LLM Baseline (одинаковый клиент)
                found = run_single_llm_baseline(doc_text, llm=client)

            elif app_idx == 1:
                # 2. Multi-Agent без арбитража цитат
                reqs = extract_requirements(doc_text, llm=client)
                req_dicts = [r.model_dump() for r in reqs]
                q_defs = QualityAgent(llm=client).run(req_dicts)
                d_defs = DomainAgent(llm=client).run(req_dicts)
                l_res = LogicAgent(llm=client).run(req_dicts)
                l_cnt = [{"defect_type": "CONTRADICTION", "criterion": "Contradiction", "quote": c.get("quote_a", ""), **c} for c in l_res.get("contradictions", [])]
                found = q_defs + d_defs + l_res.get("systemic_defects", []) + l_cnt

            else:
                # 3. Полный LangGraph с чистым временным MD файлом
                with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as tmp:
                    tmp.write(doc_text)
                    tmp_path = tmp.name

                try:
                    state = {
                        "doc_path": tmp_path,
                        "doc_name": ds_file.name,
                        "raw_text": doc_text,
                        "requirements": [],
                        "extraction_valid": False,
                        "extraction_retries": 0,
                        "extraction_status": "PENDING",
                        "quality_status": "PENDING",
                        "logic_status": "PENDING",
                        "domain_status": "PENDING",
                        "judge_status": "PENDING",
                        "quality_results": [],
                        "logic_results": {},
                        "domain_results": [],
                        "raw_defects": [],
                        "evidence_checked_defects": [],
                        "judge_decisions": [],
                        "judge_retries": 0,
                        "confirmed_defects": [],
                        "unconfirmed_defects": [],
                        "contradictions": [],
                        "summary": None,
                        "full_report": None
                    }
                    out = graph_app.invoke(state)
                    cnt_defs = [{"defect_type": "CONTRADICTION", "criterion": "Contradiction", "quote": c.get("quote_a", ""), **c} for c in out.get("contradictions", [])]
                    found = out.get("confirmed_defects", []) + cnt_defs
                finally:
                    Path(tmp_path).unlink(missing_ok=True)

            m = compute_metrics(found, expected, doc_text)
            all_precisions.append(m["precision"])
            all_recalls.append(m["recall"])
            all_f1s.append(m["f1_score"])
            all_hallucinations.append(m["hallucination_rate"])

        elapsed = round(time.time() - t0, 2)
        avg_p = round(sum(all_precisions) / len(all_precisions), 2)
        avg_r = round(sum(all_recalls) / len(all_recalls), 2)
        avg_f1 = round(sum(all_f1s) / len(all_f1s), 2)
        avg_hallucination = round(sum(all_hallucinations) / len(all_hallucinations), 1)

        results_table.add_row(
            approach_name,
            f"{avg_p:.2f}",
            f"{avg_r:.2f}",
            f"[bold]{avg_f1:.2f}[/bold]",
            f"{avg_hallucination}%",
            f"{elapsed}s"
        )

    console.print(results_table)

if __name__ == "__main__":
    evaluate_all()
