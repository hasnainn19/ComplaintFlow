"""HTTP API for submitting complaints and reading their results.

Usage (from the project root, with Docker running):
    uv run uvicorn api.main:app --reload

Interactive docs are at http://localhost:8000/docs.
"""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api.routes import auth, complaints, health, review, stats
from pipeline.config import get_settings
from pipeline.kafka import make_producer


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Create one Kafka producer when the server starts, shared by all requests."""

    app.state.producer = make_producer()
    yield

    # Runs on shutdown: wait for any messages still being sent
    app.state.producer.flush(10)


app = FastAPI(title="ComplaintFlow API", lifespan=lifespan)

# Browsers only let the demo site call the API if the API names the site's address here.
# Requests carry a bearer token, not cookies, so credentials stay off.
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origins,
    allow_methods=["GET", "POST"],
    allow_headers=["Authorization", "Content-Type"],
    # Lets the site read how long to wait after a rate-limited request
    expose_headers=["Retry-After"],
)

app.include_router(health.router)
app.include_router(complaints.router)
app.include_router(stats.router)
app.include_router(auth.router)
app.include_router(review.router)
