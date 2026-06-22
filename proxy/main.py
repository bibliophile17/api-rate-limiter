# proxy/main.py
#
# API Rate Limiter & Reverse Proxy
# ---------------------------------
# Every request comes here first.
# Step 1 → Identify the client (from X-Client-ID header or IP address)
# Step 2 → Count their requests in the last N seconds (sliding window)
# Step 3 → If under the limit → forward to backend, return response
#           If over the limit  → return 429 Too Many Requests, log it
#
# This is exactly how Nginx, AWS API Gateway, and Cloudflare work at a high level.
#
# Ports:
#   8000 → this proxy (clients talk to this)
#   9000 → fake backend (proxy forwards to this)

import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import JSONResponse
import httpx
import time

from storage.database import (
    init_db, count_requests_in_window, log_request,
    log_blocked, cleanup_old_requests, get_stats, clear_all
)

init_db()

app = FastAPI(title="Rate Limiter & Reverse Proxy")

# ── Configuration ─────────────────────────────────────────────────────────────
# These are the knobs you'd tune in production.

BACKEND_URL    = "http://localhost:9000"   # where we forward allowed requests
RATE_LIMIT     = 10                        # max requests per client
WINDOW_SECONDS = 60                        # per 60 seconds (sliding window)
CLEANUP_EVERY  = 50                        # clean old DB rows every 50 requests

request_counter = 0   # simple in-memory counter to trigger cleanup


# ── Core middleware logic ──────────────────────────────────────────────────────

def get_client_id(request: Request) -> str:
    """
    Identify who is making the request.
    We check the X-Client-ID header first (for named API clients),
    then fall back to the IP address.

    In production: you'd use an API key or authenticated user ID.
    """
    return (
        request.headers.get("X-Client-ID")
        or request.client.host
        or "unknown"
    )


def is_rate_limited(client_id: str) -> tuple[bool, int]:
    """
    Check if this client has exceeded their limit.
    Returns (is_blocked, current_count).
    """
    count = count_requests_in_window(client_id, WINDOW_SECONDS)
    return count >= RATE_LIMIT, count


# ── Endpoints ─────────────────────────────────────────────────────────────────

@app.get("/health")
def health():
    return {"status": "running", "limit": f"{RATE_LIMIT} req/{WINDOW_SECONDS}s"}


@app.get("/stats")
def stats():
    """Dashboard uses this to fetch analytics."""
    return get_stats()


@app.delete("/clear")
def clear():
    """Reset all data — useful for demos."""
    clear_all()
    return {"status": "cleared"}


@app.api_route(
    "/{path:path}",
    methods=["GET", "POST", "PUT", "DELETE"]
)
async def proxy(path: str, request: Request):
    """
    The main proxy handler — catches ALL requests not matched above.

    Flow:
      1. Identify client
      2. Check rate limit
      3. Block or forward
      4. Periodically clean up old DB rows
    """
    global request_counter

    client_id = get_client_id(request)
    endpoint  = f"/{path}"

    # ── Step 1: Check rate limit ──────────────────────────────────────────────
    blocked, current_count = is_rate_limited(client_id)

    if blocked:
        log_blocked(client_id, endpoint, reason=f"Exceeded {RATE_LIMIT} req/{WINDOW_SECONDS}s")
        return JSONResponse(
            status_code=429,
            content={
                "error":   "Too Many Requests",
                "message": f"Limit is {RATE_LIMIT} requests per {WINDOW_SECONDS} seconds.",
                "client":  client_id,
                "current": current_count,
                "limit":   RATE_LIMIT,
                "retry_after_seconds": WINDOW_SECONDS,
            },
            headers={
                # Standard HTTP headers that tell clients when to retry
                "Retry-After":             str(WINDOW_SECONDS),
                "X-RateLimit-Limit":       str(RATE_LIMIT),
                "X-RateLimit-Remaining":   "0",
                "X-RateLimit-Window":      str(WINDOW_SECONDS),
            }
        )

    # ── Step 2: Log this allowed request ─────────────────────────────────────
    log_request(client_id, endpoint)

    # ── Step 3: Forward to backend ────────────────────────────────────────────
    target_url = f"{BACKEND_URL}/{path}"
    params     = dict(request.query_params)
    body       = await request.body()

    try:
        start = time.time()
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.request(
                method  = request.method,
                url     = target_url,
                params  = params,
                content = body,
                headers = {
                    # Pass original headers through, add our own
                    **dict(request.headers),
                    "X-Forwarded-For":   client_id,
                    "X-Proxy":           "rate-limiter-v1",
                }
            )
        latency_ms = round((time.time() - start) * 1000, 1)

        # ── Step 4: Return backend response with rate limit headers ───────────
        remaining = max(0, RATE_LIMIT - current_count - 1)
        return JSONResponse(
            status_code = response.status_code,
            content     = response.json(),
            headers     = {
                "X-RateLimit-Limit":     str(RATE_LIMIT),
                "X-RateLimit-Remaining": str(remaining),
                "X-RateLimit-Window":    str(WINDOW_SECONDS),
                "X-Latency-Ms":          str(latency_ms),
            }
        )

    except httpx.ConnectError:
        raise HTTPException(
            status_code=502,
            detail="Backend service unreachable. Is it running on port 9000?"
        )

    finally:
        # Periodically clean up old rows so DB doesn't grow indefinitely
        request_counter += 1
        if request_counter % CLEANUP_EVERY == 0:
            cleanup_old_requests(WINDOW_SECONDS * 2)
