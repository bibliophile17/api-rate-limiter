# API Rate Limiter & Reverse Proxy

Every request passes through the proxy first.
The proxy checks the sliding window — if the client is under their limit,
the request is forwarded to the backend. If over, they get a 429.

---

## Architecture

```
[ Client ]
    │
    ▼ HTTP request (any endpoint)
┌─────────────────────────────┐
│   Rate Limiter Proxy         │  port 8000
│                              │
│  1. Identify client          │  X-Client-ID header or IP
│  2. Count requests in window │  SQLite sliding window query
│  3. Allow or block           │  429 if over limit
│  4. Forward to backend       │  httpx async proxy
└────────────┬────────────────┘
             │ allowed requests only
             ▼
┌─────────────────────────────┐
│   Backend Service            │  port 9000
│   /api/data                  │
│   /api/users                 │
│   /api/search                │
└─────────────────────────────┘
             │
             ▼
┌─────────────────────────────┐
│   SQLite                     │
│   request_log table          │  every allowed request
│   blocked_log table          │  every blocked request
└─────────────────────────────┘
             │
             ▼
┌─────────────────────────────┐
│   Streamlit Dashboard        │  port 8501
│   - allowed vs blocked       │
│   - volume over time         │
│   - most blocked clients     │
└─────────────────────────────┘
```

---

## Project Structure

```
rate_limiter/
├── proxy/
│   ├── main.py        # Rate limiter + reverse proxy (port 8000)
│   └── backend.py     # Fake backend service (port 9000)
├── storage/
│   └── database.py    # SQLite schema + sliding window queries
├── dashboard/
│   └── app.py         # Streamlit analytics dashboard (port 8501)
├── simulator.py       # Sends traffic from 3 clients with different behaviors
└── requirements.txt
```

---

## Run it

```bash
pip install -r requirements.txt
```

**Terminal 1 — Backend**
```bash
uvicorn proxy.backend:app --port 9000
```

**Terminal 2 — Proxy (rate limiter)**
```bash
uvicorn proxy.main:app --port 8000 --reload
```

**Terminal 3 — Simulator**
```bash
python simulator.py
```

**Terminal 4 — Dashboard**
```bash
streamlit run dashboard/app.py
```

Dashboard: http://localhost:8501
Proxy API docs: http://localhost:8000/docs

---

## Test manually

```bash
# Send 12 requests as the same client — 10 pass, 2 get blocked
for i in {1..12}; do
  curl -s -o /dev/null -w "%{http_code}\n" \
    -H "X-Client-ID: test-client" \
    http://localhost:8000/api/data
done
```

Expected output: 10x `200` then 2x `429`

---

## How the sliding window works

```
Window = 60 seconds, Limit = 10 requests

Timeline:
  10:00:00 → request 1   (count in last 60s = 1)  ✓ allow
  10:00:10 → request 2   (count in last 60s = 2)  ✓ allow
  ...
  10:00:50 → request 10  (count in last 60s = 10) ✓ allow
  10:00:55 → request 11  (count in last 60s = 10) ✗ block → 429
  10:01:05 → request 12  (count in last 60s = 9)  ✓ allow  ← request 1 fell out of window
```

This is fairer than a fixed window — no burst at the top of every minute.

---

## Key design decisions

| Decision | Reason |
|----------|--------|
| Sliding window over fixed window | No burst spike at minute boundaries — fairer and more accurate |
| SQLite over Redis | Zero setup, built into Python, sufficient for demo scale |
| Index on (client_id, timestamp) | Every rate-limit check hits this index — O(log n) not O(n) |
| X-RateLimit headers on every response | Standard — same headers used by GitHub, Stripe, Twitter APIs |
| Periodic cleanup of old rows | Prevents unbounded DB growth without a background thread |
| Async httpx for forwarding | Non-blocking — proxy doesn't stall while waiting for backend |

---

## Interview explanation (30 seconds)

"Every request hits the proxy first. The proxy identifies the client by
their API key or IP, then queries SQLite to count how many requests they've
made in the last 60 seconds. If they're under 10, we forward the request
to the backend and log it. If they're over, we return a 429 with a
Retry-After header. I used a sliding window instead of a fixed window
so clients can't burst 10 requests at 10:00:59 and another 10 at 10:01:00."
