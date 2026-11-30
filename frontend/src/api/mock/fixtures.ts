// Mock 모드 데모용 샘플 Python 프로젝트

export const SAMPLE_FILES: Record<string, string> = {
  'app/__init__.py': '',
  'app/main.py': `from fastapi import FastAPI

from app.api.routes import router

app = FastAPI(title="payment-service")
app.include_router(router)


@app.on_event("startup")
def startup():
    print("payment-service started")
`,
  'app/settings.py': `import os

DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql://localhost/payments")
STRIPE_API_KEY = "sk_live_51HqExampleKey00000"
REPORT_DIR = "/srv/reports"
PAGE_SIZE = 20
`,
  'app/api/__init__.py': '',
  'app/api/routes.py': `from fastapi import APIRouter

from app.services import billing, report

router = APIRouter()


@router.get("/reports/{report_id}/export")
def export(report_id: str, fmt: str = "pdf"):
    path = report.export_report(report_id, fmt)
    return {"path": path}


@router.get("/reports")
def list_reports(owner: str, total: int, size: int):
    rows = report.find_reports(owner)
    return {"rows": rows, "pages": report.page_count(total, size)}


@router.post("/invoices/{invoice_id}/charge")
def charge(invoice_id: int):
    try:
        return billing.charge_invoice(invoice_id)
    except:
        return {"ok": False}
`,
  'app/services/__init__.py': '',
  'app/services/report.py': `import os
import pickle
import subprocess

from app.db import get_session
from app.models import Report


def load_cache(path: str):
    with open(path, "rb") as f:
        return pickle.load(f)


def export_report(report_id: str, fmt: str) -> str:
    out = f"/tmp/report_{report_id}.{fmt}"
    cmd = f"wkhtmltopdf /srv/reports/{report_id}.html {out}"
    subprocess.run(cmd, shell=True, check=True)
    return out


def find_reports(owner: str):
    session = get_session()
    q = f"SELECT * FROM reports WHERE owner = '{owner}'"
    return session.execute(q).fetchall()


def page_count(total: int, size: int) -> int:
    return total // size
`,
  'app/services/billing.py': `from decimal import Decimal

import requests

from app.settings import STRIPE_API_KEY


def split_amount(amount: Decimal, parts: int) -> Decimal:
    return amount / parts


def charge_invoice(invoice_id: int) -> dict:
    res = requests.post(
        "https://api.stripe.com/v1/charges",
        data={"invoice": invoice_id},
        auth=(STRIPE_API_KEY, ""),
    )
    return res.json()


def fetch_rates():
    return requests.get("https://rates.internal/api", verify=False).json()
`,
  'app/utils/__init__.py': '',
  'app/utils/crypto.py': `import hashlib
import yaml


def file_digest(data: bytes) -> str:
    return hashlib.md5(data).hexdigest()


def load_config(raw: str) -> dict:
    return yaml.load(raw)


def parse_expr(expr: str):
    return eval(expr)
`,
  'tests/test_billing.py': `from decimal import Decimal

from app.services.billing import split_amount


def test_split_amount():
    assert split_amount(Decimal("10"), 2) == Decimal("5")
`,
}

export const GITHUB_SAMPLE_FILES: Record<string, string> = {
  'blog/__init__.py': '',
  'blog/views.py': `from flask import Flask, request

from blog import db

app = Flask(__name__)


@app.get("/posts")
def posts():
    tag = request.args.get("tag", "")
    cur = db.conn().cursor()
    sql = f"SELECT id, title FROM posts WHERE tag = '{tag}'"
    cur.execute(sql)
    return {"posts": cur.fetchall()}


@app.get("/posts/pages")
def pages():
    per_page = int(request.args.get("per_page", "10"))
    return {"pages": db.count_posts() // per_page}
`,
  'blog/db.py': `import sqlite3

DB_PASSWORD = "blog-admin-1234"


def conn():
    return sqlite3.connect("blog.db")


def count_posts() -> int:
    return conn().execute("SELECT COUNT(*) FROM posts").fetchone()[0]
`,
  'blog/utils.py': `def slugify(title: str) -> str:
    return "-".join(title.lower().split())
`,
}
