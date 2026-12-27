from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

import agent
import workflow
from insights import allocate, inventory, sales
from store import END, initialize, session


@asynccontextmanager
async def lifespan(app):
    initialize()
    yield


app = FastAPI(title="商序 ShopFlow Labs · 经营决策工作台", lifespan=lifespan)
app.add_middleware(
    TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"]
)
WEB = Path(__file__).parent / "web"
app.mount("/static", StaticFiles(directory=WEB))


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Query(Body):
    days: Literal[7, 14, 28]
    budget: int = Field(ge=0, le=100000)


class Ask(Query):
    question: str = Field(min_length=1, max_length=240)


class Event(Body):
    token: str = Field(pattern=r"^[a-zA-Z0-9_-]{8,64}$")


class Sale(Event):
    sku: str = Field(pattern=r"^[A-Z]{2}[0-9]{2}$")
    qty: int = Field(gt=0, le=10000)


class Draft(Event):
    budget: int = Field(ge=0, le=100000)
    basis: list[list[int | str]] = Field(max_length=100)


class Decision(Body):
    action: Literal["approved", "rejected", "received"]


@app.get("/")
def home():
    return FileResponse(WEB / "index.html")


@app.post("/api/board")
def board(q: Query):
    with session() as db:
        items = inventory(db)
        plan = allocate(items, q.budget)
        plan["basis"] = workflow.basis(items)
        return {
            "end": END,
            "sales": sales(db, q.days),
            "stock": items,
            "plan": plan,
            "model": agent.enabled(),
            "plans": [
                workflow.view(row)
                for row in db.execute("SELECT * FROM plans ORDER BY id DESC")
            ],
        }


@app.post("/api/ask")
def ask(q: Ask):
    intent, source = agent.route(q.question)
    with session() as db:
        return dict(agent.answer(db, intent, q.days, q.budget), source=source)


@app.post("/api/orders")
def purchase(q: Sale):
    with session(True) as db:
        return workflow.sell(db, q.token, q.sku, q.qty)


@app.post("/api/plans")
def submit(q: Draft):
    with session(True) as db:
        return workflow.draft(db, q.token, q.budget, q.basis)


@app.post("/api/plans/{pid}")
def decide(pid: int, q: Decision):
    with session(True) as db:
        return workflow.advance(db, pid, q.action)


@app.get("/api/audit")
def audit():
    with session() as db:
        return [dict(r) for r in db.execute("SELECT * FROM audit ORDER BY id DESC")]
