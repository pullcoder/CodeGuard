from decimal import Decimal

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
