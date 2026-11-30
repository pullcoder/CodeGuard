from fastapi import FastAPI

from app.api.routes import router

app = FastAPI(title="payment-service")
app.include_router(router)


@app.on_event("startup")
def startup():
    print("payment-service started")
