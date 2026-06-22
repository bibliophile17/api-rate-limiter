# proxy/backend.py
#
# Fake Backend Server
# --------------------
# This simulates the real service sitting behind the rate limiter.
# In a real system this would be your actual API (payments, search, etc.)
# Here it just returns simple responses so we can demo the proxy working.
#
# Run on port 9000. The proxy (port 8000) forwards allowed requests here.

from fastapi import FastAPI
import random
import time

app = FastAPI(title="Fake Backend Service")


@app.get("/")
def root():
    return {"service": "backend", "status": "healthy"}


@app.get("/api/data")
def get_data():
    # Simulate variable response time (10–80ms)
    time.sleep(random.uniform(0.01, 0.08))
    return {
        "message": "Here is your data",
        "value": random.randint(1, 1000)
    }


@app.get("/api/users")
def get_users():
    time.sleep(random.uniform(0.02, 0.06))
    return {
        "users": ["alice", "bob", "charlie"],
        "count": 3
    }


@app.get("/api/search")
def search(q: str = ""):
    time.sleep(random.uniform(0.03, 0.1))
    return {
        "query": q,
        "results": [f"result_{i}" for i in range(5)]
    }
