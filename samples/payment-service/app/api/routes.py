from fastapi import APIRouter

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
