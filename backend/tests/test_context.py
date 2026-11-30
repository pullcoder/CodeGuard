from app.analysis import context

FILES = {
    "app/__init__.py": "",
    "app/api/__init__.py": "",
    "app/api/routes.py": """from fastapi import APIRouter

from app.services import report
from ..services.billing import split

router = APIRouter()


@router.get("/reports/{report_id}/export")
def export(report_id: str):
    return report.export_report(report_id)


def helper(owner):
    return report.find(None, owner)


@router.get("/reports")
def list_reports(owner: str):
    return helper(owner)
""",
    "app/services/__init__.py": "",
    "app/services/report.py": """import subprocess


def export_report(report_id):
    cmd = f"wkhtmltopdf /srv/{report_id}.html"
    subprocess.run(cmd, shell=True)


def find(session, owner):
    q = f"SELECT * FROM t WHERE owner = '{owner}'"
    return session.execute(q)


class Repo:
    def export_report(self):
        pass
""",
    "app/services/billing.py": "def split(a, n):\n    return a / n\n",
    "broken.py": "def (:\n",
}


def test_enclosing_and_direct_entrypoint_caller():
    idx = context.build_index(FILES)
    f = idx.enclosing("app/services/report.py", 6)
    assert f and f.qualname == "export_report"
    ctx = context.caller_context(idx, "app/services/report.py", 6)
    assert "app/api/routes.py:11" in ctx and "웹 요청 진입점" in ctx
    assert "return report.export_report(report_id)" in ctx


def test_two_level_entrypoint():
    idx = context.build_index(FILES)
    ctx = context.caller_context(idx, "app/services/report.py", 10)
    assert "`helper`" in ctx and "진입점 `list_reports`" in ctx


def test_method_with_same_name_is_not_confused():
    idx = context.build_index(FILES)
    assert idx.enclosing("app/services/report.py", 16).qualname == "Repo.export_report"


def test_relative_import_and_importers():
    idx = context.build_index(FILES)
    assert "app.services.billing" in idx.imports["app/api/routes.py"]
    assert idx.importers_of("app/services/billing.py") == ["app/api/routes.py"]
    assert "app/api/routes.py" in context.file_context(idx, "app/services/report.py")


def test_module_level_and_no_callers():
    idx = context.build_index({"a.py": "import os\nos.system(x)\n", "b.py": "def lonely():\n    eval(x)\n"})
    assert "모듈 최상위" in context.caller_context(idx, "a.py", 2)
    assert "찾지 못했다" in context.caller_context(idx, "b.py", 2)


def test_secrets_in_caller_snippets_are_masked():
    files = {
        "a.py": "def f(x):\n    eval(x)\n",
        "b.py": 'import a\nTOKEN = "ghp_abcdefghijklmnopqrstuvwxyz0123"\na.f(TOKEN)\n',
    }
    idx = context.build_index(files)
    ctx = context.caller_context(idx, "a.py", 2)
    assert "ghp_" not in ctx and "MASKED" in ctx
