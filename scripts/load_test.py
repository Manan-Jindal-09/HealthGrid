"""Modest load test for an ISOLATED HealthGrid stack (Part 11).

N simulated users (threads) sign in once, then loop for D seconds over a weighted mix of
the portal's real calls: patient dashboard data, hospital list/detail, discovery (an area
that is already cached, so no Overpass call is made), matching, emergency request creation
and hospital resource updates. Reports requests/s, p50/p95/p99 latency and error rate per
endpoint.

It WRITES synthetic records (requests, resource history). Run it only against a throwaway
database seeded with database/seed_demo.py or scripts/e2e_prod_bootstrap.py, never against
production or shared services:

    backend\\venv\\Scripts\\python.exe scripts\\load_test.py --base-url http://localhost:5174 \\
        --users 20 --duration 60
"""

from __future__ import annotations

import argparse
import os
import random
import statistics
import threading
import time
from collections import defaultdict

import httpx2 as httpx

DEFAULT_DEMO_PASSWORD = "HealthGrid-Demo-2026"  # documented in docs/DEMO_SETUP.md (synthetic)
CSRF = {"X-Requested-With": "XMLHttpRequest"}

lock = threading.Lock()
timings: dict[str, list[float]] = defaultdict(list)
errors: dict[str, int] = defaultdict(int)
statuses: dict[str, dict[int, int]] = defaultdict(lambda: defaultdict(int))


def record(name: str, started: float, response: httpx.Response | None) -> None:
    elapsed = (time.perf_counter() - started) * 1000
    with lock:
        timings[name].append(elapsed)
        code = response.status_code if response is not None else 0
        statuses[name][code] += 1
        if response is None or code >= 500 or code == 0:
            errors[name] += 1


def call(client: httpx.Client, name: str, method: str, path: str, **kw: object) -> httpx.Response:
    started = time.perf_counter()
    response = None
    try:
        response = client.request(method, path, **kw)  # type: ignore[arg-type]
        return response
    finally:
        record(name, started, response)


def login(base: str, email: str, password: str) -> httpx.Client:
    client = httpx.Client(base_url=base, timeout=60)
    started = time.perf_counter()
    r = None
    try:
        r = client.post("/api/auth/login", json={"email": email, "password": password},
                        headers=CSRF)
        r.raise_for_status()
    finally:
        record("POST /auth/login", started, r)
    client.headers["Authorization"] = f"Bearer {r.json()['access_token']}"
    return client


def patient_loop(base: str, password: str, stop: float, hospital_ids: list[str]) -> None:
    c = login(base, "demo.patient@example.com", password)
    while time.monotonic() < stop:
        pick = random.random()
        if pick < 0.25:
            call(c, "GET /emergency-requests/me", "GET", "/api/emergency-requests/me")
        elif pick < 0.45:
            call(c, "GET /hospitals", "GET", "/api/hospitals")
        elif pick < 0.60 and hospital_ids:
            call(c, "GET /hospitals/{id}", "GET", f"/api/hospitals/{random.choice(hospital_ids)}")
        elif pick < 0.80:
            call(c, "GET /discovery/nearby", "GET", "/api/discovery/hospitals/nearby",
                 params={"latitude": 18.52, "longitude": 73.856, "radius_km": 10})
        elif pick < 0.92:
            call(c, "GET /patients/me", "GET", "/api/patients/me")
        else:
            r = call(c, "POST /emergency-requests", "POST", "/api/emergency-requests", json={
                "request_type": "icu_requirement", "priority": "high",
                "description": "Synthetic load test.", "symptoms_summary": "Synthetic",
                "required_resources": ["icu_beds"],
                "location": {"latitude": 18.5204, "longitude": 73.8567},
                "location_address": "Synthetic", "contact_phone": "+91 90000 00000",
                "hospital_id": None, "share_medical_info": False})
            if r.status_code == 201:
                rid = r.json()["id"]
                call(c, "POST /matching/recommendations", "POST",
                     "/api/matching/recommendations", json={"emergency_request_id": rid})
                c.post(f"/api/emergency-requests/{rid}/cancel", json={"reason": "Load test"})


def admin_loop(base: str, password: str, stop: float) -> None:
    c = login(base, "demo.admin@example.com", password)
    while time.monotonic() < stop:
        pick = random.random()
        if pick < 0.4:
            call(c, "GET /hospitals/me/requests", "GET", "/api/hospitals/me/requests")
        elif pick < 0.7:
            call(c, "GET /hospitals/me/resources", "GET", "/api/hospitals/me/resources")
        else:
            resources = c.get("/api/hospitals/me/resources").json()
            resources = resources["items"] if isinstance(resources, dict) else resources
            if not resources:
                continue
            res = random.choice(resources)
            total = res["total_quantity"]
            call(c, "POST /resources/{id}/update-availability", "POST",
                 f"/api/resources/{res['id']}/update-availability",
                 json={"version": res["version"], "total_quantity": total,
                       "occupied_quantity": random.randint(0, total),
                       "change_reason": "Synthetic load test"})


def pct(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(round(p / 100 * (len(ordered) - 1))))]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="http://localhost:5174")
    ap.add_argument("--users", type=int, default=20)
    ap.add_argument("--duration", type=int, default=60)
    ap.add_argument("--admin-share", type=float, default=0.25)
    a = ap.parse_args()
    base = a.base_url.rstrip("/")
    password = os.environ.get("DEMO_PASSWORD", DEFAULT_DEMO_PASSWORD)
    listing = httpx.get(f"{base}/api/hospitals", timeout=30).json()
    listing = listing["items"] if isinstance(listing, dict) else listing
    hospital_ids = [h["id"] for h in listing]

    admins = max(1, int(a.users * a.admin_share))
    started = time.monotonic()
    stop = started + a.duration
    threads = [threading.Thread(target=admin_loop, args=(base, password, stop)) for _ in range(admins)]
    threads += [threading.Thread(target=patient_loop, args=(base, password, stop, hospital_ids))
                for _ in range(a.users - admins)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    wall = time.monotonic() - started

    total = sum(len(v) for v in timings.values())
    all_ms = [x for v in timings.values() for x in v]
    errs = sum(errors.values())
    print(f"users={a.users} (admins={admins}) duration={wall:.1f}s requests={total} "
          f"rps={total / wall:.1f} errors={errs} ({100 * errs / max(total, 1):.2f}%)")
    print(f"overall p50={statistics.median(all_ms):.0f}ms p95={pct(all_ms, 95):.0f}ms "
          f"p99={pct(all_ms, 99):.0f}ms")
    print(f"{'endpoint':42} {'n':>6} {'p50':>7} {'p95':>7} {'max':>7}  statuses")
    for name in sorted(timings):
        v = timings[name]
        print(f"{name:42} {len(v):6d} {statistics.median(v):6.0f}ms {pct(v, 95):6.0f}ms "
              f"{max(v):6.0f}ms  {dict(statuses[name])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
