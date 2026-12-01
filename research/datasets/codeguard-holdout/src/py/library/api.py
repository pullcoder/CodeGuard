from fastapi import APIRouter
from fastapi.responses import HTMLResponse, RedirectResponse

from . import service

router = APIRouter()


@router.get("/search")
def search(q: str):
    return service.find_books(service.connect(), q)


@router.post("/backup")
def run_backup(name: str):
    service.backup(name)
    return {"ok": True}


@router.get("/hello", response_class=HTMLResponse)
def hello(name: str):
    return "<h1>Hello " + name + "</h1>"


@router.get("/go")
def go(next: str):
    return RedirectResponse(next)


@router.delete("/admin/members/{member_id}")
def delete_member(member_id: int):
    service.delete_member(member_id)
    return {"deleted": member_id}
