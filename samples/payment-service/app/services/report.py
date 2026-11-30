import os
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
