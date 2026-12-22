"""FastAPI HTTP status endpoint for the bot."""

import logging
import os
import secrets
from collections import deque

import uvicorn
from fastapi import FastAPI, Header, HTTPException, Depends, Query
from fastapi.responses import RedirectResponse

from . import docker_control, permissions
from .config import (
    STATUS_TOKEN,
    STATUS_PORT,
    ALLOWED_CONTAINERS,
    LOG_FILE,
    BOT_TOKEN,
)

app = FastAPI()


async def verify_token(
    x_auth_token: str = Header(None, alias="X-Auth-Token"),
    query_token: str = Query(None, alias="token"),
):
    # Without a STATUS_TOKEN the endpoint is open, and status() leaves out the
    # permission map and logs.
    if not STATUS_TOKEN:
        return

    token = x_auth_token or query_token
    if not token or not secrets.compare_digest(token.encode(), STATUS_TOKEN.encode()):
        raise HTTPException(status_code=401, detail="Unauthorized")


@app.get("/healthz")
def healthz():
    return {"ok": True}


@app.get("/")
def root():
    return RedirectResponse(url="/status")


@app.get("/status", dependencies=[Depends(verify_token)])
def status():
    out = {}
    for name in ALLOWED_CONTAINERS:
        # health is None for containers with no Docker healthcheck configured.
        # status is the literal string "error" (not None/"not found") if the
        # Docker daemon itself was unreachable for this container -- see M2 in
        # docker_control.container_status(). No special-casing needed here:
        # the string passes straight through as an honest signal to monitoring.
        out[name] = {
            "status": docker_control.container_status(name),
            "health": docker_control.container_health(name),
        }

    if not STATUS_TOKEN:
        # Log lines carry Discord usernames, user IDs and typed commands, and the
        # permission map names the roles worth targeting -- never serve either to
        # an unauthenticated caller.
        return {"ok": True, "containers": out}

    current_perms = permissions.list_permissions()

    recent_logs = []
    if os.path.exists(LOG_FILE):
        try:
            with open(LOG_FILE, "r", encoding="utf-8", errors="replace") as f:
                recent_logs = list(deque(f, maxlen=50))
                recent_logs = [line.strip().replace(BOT_TOKEN, "[REDACTED]") for line in recent_logs]
                if STATUS_TOKEN != BOT_TOKEN:
                    recent_logs = [line.replace(STATUS_TOKEN, "[REDACTED]") for line in recent_logs]
        except Exception:
            logging.exception("Error reading logs for status endpoint")
            recent_logs = ["Error reading logs"]

    return {
        "ok": True,
        "containers": out,
        "permissions": current_perms,
        "logs": recent_logs,
    }


def start_api():
    config = uvicorn.Config(app, host="0.0.0.0", port=STATUS_PORT, log_level="warning")
    server = uvicorn.Server(config)
    return server.run()
