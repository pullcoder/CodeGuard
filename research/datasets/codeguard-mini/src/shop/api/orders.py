from flask import Flask, request

from shop.services import orders, reports

app = Flask(__name__)


@app.get("/orders")
def list_orders():
    customer = request.args.get("customer", "")
    return {"orders": orders.find_by_customer(customer)}


@app.get("/orders/export")
def export_orders():
    fmt = request.args.get("fmt", "csv")
    return {"path": reports.export(fmt)}


@app.get("/orders/page")
def page():
    size = int(request.args.get("size", "10"))
    return {"pages": orders.page_count(orders.total(), size)}


@app.get("/admin/orders/<int:order_id>/delete")
def delete_order(order_id):
    orders.delete(order_id)
    return {"ok": True}
