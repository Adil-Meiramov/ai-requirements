import subprocess
from pathlib import Path

def test_cli_integration_run():
    repo_root = Path(__file__).parent.parent
    cmd = [
        "python",
        str(repo_root / "main.py"),
        str(repo_root / "docs" / "requirements.md"),
        str(repo_root / "reports" / "test_report.md")
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, cwd=str(repo_root))
    assert res.returncode == 0
    report_file = repo_root / "reports" / "test_report.md"
    assert report_file.exists()
    content = report_file.read_text(encoding="utf-8")
    assert "Отчёт о статической проверке требований" in content
    assert "Паспорт прогона" in content
