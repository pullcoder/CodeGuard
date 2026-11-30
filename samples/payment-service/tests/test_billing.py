from decimal import Decimal

from app.services.billing import split_amount


def test_split_amount():
    assert split_amount(Decimal("10"), 2) == Decimal("5")
