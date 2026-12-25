from fastapi import FastAPI

from app.api import ask, feedback, health

app = FastAPI(title="AI Agent Tì kiếm")

app.include_router(health.router)
app.include_router(ask.router)
app.include_router(feedback.router)
