"""Live end-to-end smoke test for HealthGrid (Part 11).

Drives the four roles through a RUNNING HealthGrid over real HTTP and WebSocket, the way the
portals do: patient request -> matching -> hospital acceptance -> ambulance dispatch -> GPS ->
destination change -> completion, plus cross-tenant / IDOR denials, audit visibility and the
discovery endpoint.

It WRITES synthetic records. Run it only against a throwaway database seeded with
``database/seed_demo.py`` (never against real data, never against production):

    backend\\venv\\Scripts\\python.exe scripts\\e2e_live_smoke.py --base-url http://localhost:5174

Demo password: DEMO_PASSWORD environment variable, else the documented local default.
Exit code 0 when every check passes; each check is printed as PASS/FAIL.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import httpx2 as httpx
import websockets

DEFAULT_DEMO_PASSWORD = "HealthGrid-Demo-2026"  # documented in docs/DEMO_SETUP.md (synthetic)
CSRF = {"X-Requested-With": "XMLHttpRequest"}
ORIGIN = ""  # browser Origin for the WebSocket handshake; set from --origin


@dataclass
class Results:
    passed: int = 0
    failed: list[str] = field(default_factory=list)

    def check(self, name: str, condition: bool, detail: Any = "") -> bool:
        if condition:
            self.passed += 1
            print(f"PASS  {name}")
        else:
            self.failed.append(name)
            print(f"FAIL  {name}  {str(detail)[:300]}")
        return condition


@dataclass
class Session:
    client: httpx.Client
    token: str
    user: dict
    set_cookie: str = ""

    def h(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}"}

    def get(self, path: str, **kw: Any) -> httpx.Response:
        return self.client.get(path, headers=self.h(), **kw)

    def post(self, path: str, body: Any = None, **kw: Any) -> httpx.Response:
        return self.client.post(path, json=body if body is not None else {}, headers=self.h(), **kw)

    def patch(self, path: str, body: Any, **kw: Any) -> httpx.Response:
        return self.client.patch(path, json=body, headers=self.h(), **kw)


def login(base: str, email: str, password: str) -> Session:
    client = httpx.Client(base_url=base, timeout=30)
    r = client.post(
        "/api/auth/login",
        json={"email": email, "password": password, "remember_me": False},
        headers=CSRF,
    )
    r.raise_for_status()
    body = r.json()
    session = Session(client, body["access_token"], body["user"])
    session.set_cookie = r.headers.get("set-cookie", "")
    return session


def items(body: Any) -> list:
    return body["items"] if isinstance(body, dict) and "items" in body else body


async def ws_collect(
    base: str, who: Session, channels: list[str], seconds: float, ready: asyncio.Event
) -> list[dict]:
    ticket = who.post("/api/realtime/ticket").json()["ticket"]
    url = base.replace("http", "ws", 1) + f"/api/ws?ticket={ticket}"
    events: list[dict] = []
    async with websockets.connect(url, origin=ORIGIN or base, open_timeout=20) as ws:
        for channel in channels:
            await ws.send(json.dumps({"action": "subscribe", "channel": channel}))
        ready.set()
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            try:
                raw = await asyncio.wait_for(ws.recv(), timeout=max(0.1, end - time.monotonic()))
            except TimeoutError:
                break
            events.append(json.loads(raw))
    return events


def run(base: str, password: str) -> Results:
    res = Results()
    c = httpx.Client(base_url=base, timeout=30)

    # --- Health and anonymous access ------------------------------------------------------
    res.check("health live 200", c.get("/api/health/live").status_code == 200)
    ready = c.get("/api/health/ready")
    res.check("health ready 200 (db+redis up)", ready.status_code == 200, ready.text)
    res.check("anonymous /api/auth/me 401", c.get("/api/auth/me").status_code == 401)
    bad = c.post(
        "/api/auth/login", json={"email": "demo.patient@example.com", "password": "wrong-pass-1"},
        headers=CSRF,
    )
    res.check("wrong password 401", bad.status_code == 401, bad.text)
    no_csrf = c.post(
        "/api/auth/login", json={"email": "demo.patient@example.com", "password": password}
    )
    res.check("login without CSRF header refused (403)", no_csrf.status_code == 403, no_csrf.text)

    patient = login(base, "demo.patient@example.com", password)
    admin = login(base, "demo.admin@example.com", password)
    admin2 = login(base, "demo.admin2@example.com", password)
    staff = login(base, "demo.staff@example.com", password)
    crew = login(base, "demo.operator@example.com", password)
    res.check("all four roles log in", True)
    res.check(
        "refresh cookie is HttpOnly",
        "httponly" in patient.set_cookie.lower(),
        patient.set_cookie.split("=")[0],
    )

    # --- Role restrictions ---------------------------------------------------------------
    res.check("patient -> verification queue 403",
              patient.get("/api/verification/hospitals").status_code == 403)
    res.check("patient -> hospital requests 403",
              patient.get("/api/hospitals/me/requests").status_code == 403)
    res.check("crew -> hospital admin endpoints 403",
              crew.get("/api/hospitals/me/requests").status_code == 403)
    res.check("admin -> verification review 403",
              admin.get("/api/verification/hospitals").status_code == 403)
    res.check("patient -> audit log 403", patient.get("/api/audit-logs").status_code == 403)
    res.check("crew -> audit log 403", crew.get("/api/audit-logs").status_code == 403)
    res.check("staff -> verification queue 200",
              staff.get("/api/verification/hospitals").status_code == 200)

    hospital = admin.get("/api/hospitals/me").json()
    hospital_id = hospital["id"]
    other = admin2.get("/api/hospitals/me").json()
    res.check("two demo hospitals are distinct", hospital_id != other["id"])

    # --- Patient profile and discovery ---------------------------------------------------
    prof = patient.patch("/api/patients/me", {"city": "Pune"})
    res.check("patient profile update 200", prof.status_code == 200, prof.text)
    near = patient.get(
        "/api/discovery/hospitals/nearby",
        params={"latitude": 18.52, "longitude": 73.856, "radius_km": 10},
    )
    res.check("discovery nearby 200", near.status_code == 200, near.text)
    if near.status_code == 200:
        body = near.json()
        res.check("discovery carries OSM attribution", "OpenStreetMap" in json.dumps(body))
        kinds = {i["discovery_status"] for i in body["items"]}
        res.check("discovery lists verified partners", "verified_partner" in kinds, kinds)
        res.check("discovery lists unregistered hospitals", "discovered_unverified" in kinds, kinds)
        unverified = [i for i in body["items"] if i["discovery_status"] != "verified_partner"]
        res.check(
            "discovered hospitals never claim resources",
            all(not i.get("resources") for i in unverified),
        )
    bad_radius = patient.get(
        "/api/discovery/hospitals/nearby",
        params={"latitude": 18.52, "longitude": 73.856, "radius_km": 7},
    )
    res.check("discovery invalid radius 422", bad_radius.status_code == 422)

    # --- Emergency request, matching, selection -------------------------------------------
    payload = {
        "request_type": "icu_requirement",
        "priority": "high",
        "description": "Synthetic live E2E.",
        "symptoms_summary": "Synthetic",
        "required_resources": ["icu_beds"],
        "location": {"latitude": 18.5204, "longitude": 73.8567},
        "location_address": "Synthetic address",
        "contact_phone": "+91 90000 00000",
        "hospital_id": None,
        "share_medical_info": False,
    }
    r = patient.post("/api/emergency-requests", payload)
    res.check("create emergency request 201", r.status_code == 201, r.text)
    request = r.json()
    rid = request["id"]
    res.check("new request is 'submitted' (not accepted)", request["status"] == "submitted")
    res.check("admin2 cannot see unassigned request (404)",
              admin2.get(f"/api/hospitals/me/requests/{rid}").status_code == 404)

    m = patient.post("/api/matching/recommendations", {"emergency_request_id": rid})
    res.check("matching 200", m.status_code == 200, m.text)
    match = m.json()
    ranked = [x["hospital"]["id"] for x in match.get("results", [])]
    res.check("matching returns ranked partners", bool(ranked), match)
    res.check("matching carries algorithm version", bool(match.get("algorithm_version")))
    res.check("matching response has no medical text",
              "Synthetic live E2E." not in json.dumps(match))
    target = hospital_id if hospital_id in ranked else (ranked[0] if ranked else hospital_id)
    sel = patient.post(f"/api/emergency-requests/{rid}/select-hospital", {"hospital_id": target})
    res.check("select hospital 200", sel.status_code == 200, sel.text)
    res.check("selection -> pending_hospital_review",
              sel.json().get("status") == "pending_hospital_review")

    # Owner of the selected hospital
    owner, outsider = (admin, admin2) if target == hospital_id else (admin2, admin)
    owner_hospital = owner.get("/api/hospitals/me").json()["id"]

    # IDOR on the request
    res.check("outsider hospital cannot read request (404)",
              outsider.get(f"/api/hospitals/me/requests/{rid}").status_code == 404)
    res.check("outsider hospital cannot accept request (404)",
              outsider.post(f"/api/hospitals/me/requests/{rid}/accept").status_code == 404)
    other_patient_view = crew.get(f"/api/emergency-requests/{rid}")
    res.check("crew cannot read patient request", other_patient_view.status_code in (403, 404))

    # Accept, with realtime event to the patient
    async def accept_with_event() -> list[dict]:
        ready_evt = asyncio.Event()
        task = asyncio.create_task(ws_collect(base, patient, [], 4, ready_evt))
        waiter = asyncio.create_task(ready_evt.wait())
        await asyncio.wait({task, waiter}, timeout=25, return_when=asyncio.FIRST_COMPLETED)
        if not ready_evt.is_set():
            waiter.cancel()
            if task.done():
                task.result()  # re-raise the handshake error
            raise RuntimeError("WebSocket did not connect within 25 s")
        await asyncio.sleep(0.5)
        acc = await asyncio.to_thread(owner.post, f"/api/hospitals/me/requests/{rid}/accept",
                                      {"note": "Synthetic"})
        res.check("owner hospital accepts 200", acc.status_code == 200, acc.text)
        return await task

    async def foreign_origin() -> bool:
        ticket = patient.post("/api/realtime/ticket").json()["ticket"]
        url = base.replace("http", "ws", 1) + f"/api/ws?ticket={ticket}"
        try:
            async with websockets.connect(url, origin="https://evil.example",
                                          open_timeout=20) as ws:
                await asyncio.wait_for(ws.recv(), timeout=5)
        except Exception:  # noqa: BLE001 - any refusal (handshake or close) counts
            return True
        return False

    res.check("websocket from a foreign origin refused", asyncio.run(foreign_origin()))
    reuse = patient.post("/api/realtime/ticket").json()["ticket"]

    async def ticket_twice() -> bool:
        url = base.replace("http", "ws", 1) + f"/api/ws?ticket={reuse}"
        async with websockets.connect(url, origin=ORIGIN or base, open_timeout=20):
            pass
        try:
            async with websockets.connect(url, origin=ORIGIN or base, open_timeout=20) as ws:
                first = json.loads(await asyncio.wait_for(ws.recv(), timeout=5))
        except Exception:  # noqa: BLE001 - refused during the handshake or closed at once
            return True
        return first.get("event_type") == "connection.error"

    res.check("websocket ticket is single use", asyncio.run(ticket_twice()))
    events = asyncio.run(accept_with_event())
    types = [e.get("event_type") for e in events]
    res.check("patient receives emergency_request.accepted over WebSocket",
              "emergency_request.accepted" in types, types)
    res.check("websocket events carry no medical text / phone",
              "Synthetic live E2E." not in json.dumps(events) and "90000" not in json.dumps(events))
    hist = patient.get(f"/api/emergency-requests/{rid}/history")
    res.check("request history lists accepted",
              "accepted" in [x["new_status"] for x in hist.json()], hist.text)

    # --- Ambulance dispatch and GPS -------------------------------------------------------
    if owner is admin:
        ambulances = items(admin.get("/api/hospitals/me/ambulances").json())
        amb = next((a for a in ambulances if a["ambulance_number"] == "SYN-AMB-001"), None)
        res.check("demo ambulance SYN-AMB-001 present", amb is not None)
        duty = crew.post("/api/operators/me/duty", {"on_duty": True})
        res.check("operator goes on duty", duty.status_code == 200, duty.text)
        d = admin.post(f"/api/hospitals/me/requests/{rid}/ambulance-assignments",
                       {"ambulance_id": amb["id"]})
        res.check("dispatch ambulance 201", d.status_code == 201, d.text)
        aid = d.json()["id"]
        trip = f"/api/ambulance-assignments/{aid}"
        fix = {"latitude": 18.53, "longitude": 73.86, "accuracy_meters": 10}

        def send(lat: float = 18.53) -> httpx.Response:
            return crew.post(f"{trip}/location", {**fix, "latitude": lat,
                                                  "recorded_at": datetime.now(UTC).isoformat()})

        res.check("GPS refused before acceptance (409)", send().status_code == 409)
        res.check("admin2 cannot read trip (404)", admin2.get(trip).status_code == 404)
        for action in ("accept", "start"):
            a = crew.post(f"{trip}/{action}")
            res.check(f"crew {action} 200", a.status_code == 200, a.text)
        ok = send()
        res.check("GPS accepted while tracking", ok.status_code == 200, ok.text)
        bad_fix = crew.post(f"{trip}/location", {"latitude": 123, "longitude": 73.86,
                                                 "accuracy_meters": 5,
                                                 "recorded_at": datetime.now(UTC).isoformat()})
        res.check("invalid latitude 422", bad_fix.status_code == 422)
        res.check("patient cannot post GPS", patient.post(f"{trip}/location", fix).status_code
                  in (403, 404, 422))
        pv = patient.get(trip).json()
        res.check("patient trip view has no crew phone",
                  not (pv.get("operator") or {}).get("phone"), pv.get("operator"))
        res.check("patient gets no trail", patient.get(f"{trip}/trail").json() == [])
        route = patient.get(f"{trip}/route")
        res.check("route endpoint answers", route.status_code == 200, route.text)
        if route.status_code == 200:
            rb = route.json()
            res.check("ETA never traffic-aware", rb.get("traffic_aware") in (False, None), rb)

        # Destination change: crew proposes admin2's hospital, only admin2 approves.
        opts = crew.get(f"{trip}/destination-options")
        res.check("destination options 200", opts.status_code == 200, opts.text)
        dc = crew.post(f"{trip}/destination-change-requests",
                       {"proposed_hospital_id": other["id"],
                        "reason": "Synthetic: road closed on the planned route"})
        res.check("crew proposes destination change 201", dc.status_code == 201, dc.text)
        if dc.status_code == 201:
            cid = dc.json()["id"]
            dup = crew.post(f"{trip}/destination-change-requests",
                            {"proposed_hospital_id": other["id"], "reason": "Synthetic second"})
            res.check("second pending change refused (409)", dup.status_code == 409, dup.text)
            res.check("dispatching hospital cannot approve (403/404)",
                      admin.post(f"/api/destination-change-requests/{cid}/approve").status_code
                      in (403, 404))
            ap = admin2.post(f"/api/destination-change-requests/{cid}/approve")
            res.check("proposed hospital approves 200", ap.status_code == 200, ap.text)
            t = admin2.get(trip)
            res.check("receiving hospital sees trip", t.status_code == 200, t.text)
            res.check("receiving hospital gets no patient contact",
                      t.json().get("patient_contact") is None, t.json().get("patient_contact"))
            res.check("trip destination is the new hospital",
                      json.dumps(t.json()).count(other["id"]) >= 1)

        for action in ("arrive_pickup", "onboard", "depart", "arrive_hospital", "complete"):
            a = crew.post(f"{trip}/{action}")
            res.check(f"crew {action} 200", a.status_code == 200, a.text)
        after = send()
        res.check("GPS refused after completion (409)", after.status_code == 409, after.text)
        done = admin.post(f"/api/hospitals/me/requests/{rid}/complete")
        res.check("hospital completes request 200", done.status_code == 200, done.text)

    # --- Resource update with optimistic locking ------------------------------------------
    resources = items(owner.get("/api/hospitals/me/resources").json())
    if resources:
        res0 = resources[0]
        total = res0["total_quantity"]
        up = owner.post(f"/api/resources/{res0['id']}/update-availability",
                        {"version": res0["version"], "total_quantity": total,
                         "occupied_quantity": min(total, res0["occupied_quantity"]),
                         "change_reason": "Synthetic live E2E"})
        res.check("resource update 200", up.status_code == 200, up.text)
        stale = owner.post(f"/api/resources/{res0['id']}/update-availability",
                           {"version": res0["version"], "total_quantity": total,
                            "occupied_quantity": 0, "change_reason": "stale"})
        res.check("stale resource version 409", stale.status_code == 409, stale.text)
        over = owner.post(f"/api/resources/{res0['id']}/update-availability",
                          {"version": up.json()["version"], "total_quantity": total,
                           "occupied_quantity": total + 1, "change_reason": "over"})
        res.check("occupied > total rejected (422)", over.status_code == 422, over.text)
        foreign = outsider.post(f"/api/resources/{res0['id']}/update-availability",
                                {"version": 1, "total_quantity": 1, "occupied_quantity": 0,
                                 "change_reason": "Synthetic outsider write"})
        res.check("outsider cannot update resource (404)", foreign.status_code in (403, 404),
                  f"{foreign.status_code} {foreign.text}")

    # --- Audit visibility -----------------------------------------------------------------
    al = owner.get("/api/audit-logs")
    res.check("hospital admin reads own audit log 200", al.status_code == 200, al.text)
    if al.status_code == 200:
        text = json.dumps(al.json())
        res.check("audit log exposes no IPs / auth events",
                  "ip_address" not in text and '"auth.' not in text)
        res.check("audit log entries belong to own hospital",
                  all(e.get("hospital_id") in (None, owner_hospital)
                      for e in items(al.json())))
    res.check("staff reads audit log 200", staff.get("/api/audit-logs").status_code == 200)

    # --- Logout ends the session ----------------------------------------------------------
    lo = patient.client.post("/api/auth/logout", headers={**CSRF, **patient.h()})
    res.check("logout 200/204", lo.status_code in (200, 204), lo.text)
    res.check("access after logout refused (401)",
              patient.get("/api/auth/me").status_code == 401)
    rf = patient.client.post("/api/auth/refresh", headers=CSRF)
    res.check("refresh after logout refused (401)", rf.status_code == 401, rf.text)
    return res


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--base-url", default="http://localhost:5174")
    parser.add_argument("--origin", default="", help="Origin header for the WebSocket "
                        "(must be in the server's allow-list; defaults to --base-url)")
    args = parser.parse_args()
    global ORIGIN
    ORIGIN = args.origin.rstrip("/")
    password = os.environ.get("DEMO_PASSWORD", DEFAULT_DEMO_PASSWORD)
    started = time.monotonic()
    res = run(args.base_url.rstrip("/"), password)
    print(f"\n{res.passed} passed, {len(res.failed)} failed in {time.monotonic() - started:.1f}s")
    for name in res.failed:
        print(f"  failed: {name}")
    return 1 if res.failed else 0


if __name__ == "__main__":
    sys.exit(main())
