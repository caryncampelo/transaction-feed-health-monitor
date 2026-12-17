"""
Transaction Feed Health Monitor — FastAPI application entry point.
"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from database import create_tables
from routers import customer, ingestion, internal

app = FastAPI(
    title="Transaction Feed Health Monitor",
    description="Validates daily SFTP transaction files and manages coverage gap workflows.",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(ingestion.router)
app.include_router(internal.router)
app.include_router(customer.router)


@app.on_event("startup")
def on_startup():
    create_tables()


@app.get("/")
def health():
    return {"status": "ok", "service": "Transaction Feed Health Monitor"}
