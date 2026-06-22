# simulator.py
#
# Sends realistic traffic through the proxy to demo rate limiting.
# Simulates 3 clients — one well-behaved, one aggressive, one very aggressive.
# Run this and watch the dashboard fill up.

import httpx
import time
import random

PROXY_URL = "http://localhost:8000"

# Three simulated clients with different behaviors
CLIENTS = {
    "client-alice":   {"requests_per_second": 0.5,  "description": "well-behaved"},
    "client-bob":     {"requests_per_second": 3.0,  "description": "aggressive"},
    "client-charlie": {"requests_per_second": 6.0,  "description": "very aggressive"},
}

ENDPOINTS = ["/api/data", "/api/users", "/api/search?q=apple"]

def send_request(client_id: str):
    endpoint = random.choice(ENDPOINTS)
    try:
        resp = httpx.get(
            f"{PROXY_URL}{endpoint}",
            headers={"X-Client-ID": client_id},
            timeout=3
        )
        status = resp.status_code
        icon   = "✓" if status == 200 else "✗ BLOCKED"
        print(f"  [{client_id:<18}] {endpoint:<20} → {status} {icon}")
    except Exception as e:
        print(f"  [{client_id}] Error: {e}")


if __name__ == "__main__":
    print("Sending traffic through the rate limiter...\n")
    print("Client behaviors:")
    for name, cfg in CLIENTS.items():
        print(f"  {name}: {cfg['requests_per_second']} req/s ({cfg['description']})")
    print("\nPress Ctrl+C to stop.\n")

    # Track when each client last sent a request
    last_sent = {c: 0.0 for c in CLIENTS}

    while True:
        now = time.time()
        for client_id, cfg in CLIENTS.items():
            interval = 1.0 / cfg["requests_per_second"]
            if now - last_sent[client_id] >= interval:
                send_request(client_id)
                last_sent[client_id] = now
        time.sleep(0.05)
