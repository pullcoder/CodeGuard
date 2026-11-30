import os

DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql://localhost/payments")
STRIPE_API_KEY = "sk_live_51HqExampleKey00000"
REPORT_DIR = "/srv/reports"
PAGE_SIZE = 20
