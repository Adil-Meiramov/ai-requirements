import os
import sys
import argparse
import json
from pathlib import Path
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from validator.config import load_config
from validator.models import FullReport
from validator.graph import build_validator_graph
from validator.generator.reporter import MarkdownReporter, HTMLReporter

console = Console()

def main():
    parser = argparse.ArgumentParser(
        description="SpecGuard AI — LangGraph Multi-Agent Requirements Validator для FinTech",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter
    )
    parser.add_argument("input_path", nargs="?", default="docs/requirements.md", help="Путь к исходному файлу требований (.md, .txt, .pdf)")
    parser.add_argument("output_path", nargs="?", default="reports/requirements_validation_report.md", help="Путь для сохранения отчёта Markdown (.md)")
    parser.add_argument("--html", default=None, help="Путь для сохранения интерактивного HTML отчёта")
    parser.add_argument("--json", default=None, help="Путь для сохранения машиночитаемого JSON отчёта")

    args = parser.parse_args()

    input_file = Path(args.input_path)
    output_file = Path(args.output_path)

    console.print(Panel.fit(
        "[bold cyan]🛡️ SpecGuard AI — LangGraph Multi-Agent Requirements Gate[/bold cyan]\n"
        "[dim]Статическая верификация ТЗ: ISO 29148, IEEE 830, RFC 7231, PCI-DSS v4.0[/dim]",
        border_style="cyan"
    ))

    if not input_file.exists():
        console.print(f"[bold red]Ошибка:[/bold red] Файл требований не найден: {input_file}")
        sys.exit(1)

    # 1. Загрузка конфигурации
    config = load_config()
    console.print(f"[green]✔[/green] Конфигурация: Модель [bold]{config.primary_llm.model}[/bold] | Оркестратор: [bold cyan]LangGraph StateGraph[/bold cyan]")

    # 2. Сборка графа агентов
    app = build_validator_graph(config)

    initial_state = {
        "doc_path": str(input_file),
        "doc_name": input_file.name,
        "raw_text": "",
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

    console.print(f"[yellow]⚙ Запуск пайплайна LangGraph на документе:[/yellow] [bold]{input_file}[/bold]...")
    result_state = app.invoke(initial_state)

    full_report = FullReport(**result_state["full_report"])
    s = full_report.summary

    # 3. Вывод результатов в консоль
    table = Table(title="Итоговые метрики валидации (LangGraph StateGraph)", border_style="cyan")
    table.add_column("Метрика", style="bold")
    table.add_column("Значение", style="green")

    table.add_row("Всего требований", str(s.total_requirements))
    table.add_row("Подтверждённых дефектов", f"[bold red]{s.confirmed_defects_count}[/bold red]")
    table.add_row("  - Критических (Critical)", f"[red]{s.critical_defects}[/red]")
    table.add_row("  - Существенных (Major)", f"[yellow]{s.major_defects}[/yellow]")
    table.add_row("  - Незначительных (Minor)", f"[white]{s.minor_defects}[/white]")
    table.add_row("Плотность дефектов (Defect Density)", f"{s.defect_density} на требование")
    
    rqi_style = "red" if s.rqi_score < 60 else ("yellow" if s.rqi_score < 80 else "green")
    table.add_row("Нормализованный RQI (0-100%)", f"[{rqi_style}]{s.rqi_score}%[/{rqi_style}]")
    table.add_row("Вердикт Go / No-Go", f"{s.verdict}")
    console.print(table)

    # 4. Сохранение отчётов
    output_file.parent.mkdir(parents=True, exist_ok=True)
    md_content = MarkdownReporter.generate(full_report)
    with open(output_file, "w", encoding="utf-8") as f:
        f.write(md_content)
    console.print(f"[bold green]✔ Отчёт Markdown сохранён:[/bold green] [underline]{output_file}[/underline]")

    html_target = Path(args.html) if args.html else output_file.with_suffix(".html")
    html_target.parent.mkdir(parents=True, exist_ok=True)
    html_content = HTMLReporter.generate(full_report)
    with open(html_target, "w", encoding="utf-8") as f:
        f.write(html_content)
    console.print(f"[bold green]✔ Интерактивный HTML сохранён:[/bold green] [underline]{html_target}[/underline]")

    if args.json:
        json_target = Path(args.json)
        json_target.parent.mkdir(parents=True, exist_ok=True)
        with open(json_target, "w", encoding="utf-8") as f:
            json.dump(full_report.model_dump(), f, ensure_ascii=False, indent=2)
        console.print(f"[bold green]✔ Машиночитаемый JSON сохранён:[/bold green] [underline]{json_target}[/underline]")

    console.print("\n[bold cyan]Готово! Аудит успешно выполнен.[/bold cyan]")

if __name__ == "__main__":
    main()
