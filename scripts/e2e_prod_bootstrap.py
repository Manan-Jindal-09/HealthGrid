"""Bootstrap a THROWAWAY production-mode stack for scripts/e2e_live_smoke.py (Part 11).

``database/seed_demo.py`` refuses staging/production, so this script builds the same synthetic
demo accounts the way a real deployment is set up:

* two hospitals register through the public API (pending), verification staff are created
  with the management CLI (``docker exec ... python -m app.cli``) and approve them;
* the patient self-registers; the ambulance operator is invited with the CLI and accepts the
  invitation through the API;
* the first hospital adds ICU/oxygen beds, a department and ambulance SYN-AMB-001 with the
  operator as crew.

Every record is synthetic and uses example.com addresses. Never run it against a stack that
holds real data. Usage (production test stack published on 8088):

    backend\\venv\\Scripts\\python.exe scripts\\e2e_prod_bootstrap.py \\
        --base-url http://127.0.0.1:8088 --backend-container healthgrid-prodtest-backend-1
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys

import httpx2 as httpx

DEFAULT_DEMO_PASSWORD = "HealthGrid-Demo-2026"  # documented in docs/DEMO_SETUP.md (synthetic)
CSRF = {"X-Requested-With": "XMLHttpRequest"}


def cli(container: str, *args: str, stdin: str | None = None) -> str:
    result = subprocess.run(
        ["docker", "exec", "-i", container, "python", "-m", "app.cli", *args],
        input=stdin, capture_output=True, text=True, check=False,
    )
    if result.returncode != 0 and "already" not in (result.stdout + result.stderr).lower():
        raise SystemExit(f"CLI {args[0]} failed: {result.stderr.strip()[:300]}")
    return result.stdout


def login(c: httpx.Client, email: str, password: str) -> dict[str, str]:
    r = c.post("/api/auth/login", json={"email": email, "password": password}, headers=CSRF)
    r.raise_for_status()
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def hospital(number: str, admin_email: str, name: str, lat: float, lon: float, pw: str) -> dict:
    return {
        "hospital": {
            "name": name, "registration_number": number,
            "hospital_type": "multispecialty_hospital", "ownership_type": "private",
            "description": "Synthetic demo hospital (Part 11 production smoke).",
            "email": f"contact-{number.lower()}@example.com", "phone": "+91 20 4000 1000",
            "emergency_phone": "+91 20 4000 1111", "address_line": "Synthetic Road",
            "city": "Pune", "state": "Maharashtra", "postal_code": "411005",
            "latitude": lat, "longitude": lon, "open_24_hours": True,
            "emergency_services_available": True,
        },
        "admin": {"full_name": f"Admin {number} (synthetic)", "email": admin_email,
                  "phone": "+91 98000 00001", "password": pw, "password_confirm": pw},
        "accept_terms": True, "authorized_representative": True,
    }


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--base-url", default="http://127.0.0.1:8088")
    p.add_argument("--backend-container", default="healthgrid-prodtest-backend-1")
    a = p.parse_args()
    pw = os.environ.get("DEMO_PASSWORD", DEFAULT_DEMO_PASSWORD)
    c = httpx.Client(base_url=a.base_url.rstrip("/"), timeout=120)

    ids = {}
    for number, email, name, lat, lon in (
        ("SYN-P11-0001", "demo.admin@example.com", "Riverside P11 (synthetic)", 18.5308, 73.8475),
        ("SYN-P11-0002", "demo.admin2@example.com", "Hillview P11 (synthetic)", 18.5590, 73.8070),
    ):
        r = c.post("/api/auth/register/hospital", json=hospital(number, email, name, lat, lon, pw))
        if r.status_code not in (201, 409):
            raise SystemExit(f"hospital registration failed: {r.status_code} {r.text[:300]}")
        ids[number] = c.get("/api/hospitals/me", headers=login(c, email, pw)).json()["id"]
    print("hospitals registered (pending until approved)")

    cli(a.backend_container, "create-verification-staff", "--email", "demo.staff@example.com",
        "--full-name", "Verification Staff (synthetic)", "--password-stdin", stdin=pw + "\n")
    staff = login(c, "demo.staff@example.com", pw)
    for hid in ids.values():
        review = f"/api/verification/hospitals/{hid}/review"
        c.post(review, json={"action": "start_review"}, headers=staff)
        r = c.post(review, json={"action": "approve", "notes": "Synthetic."}, headers=staff)
        if r.status_code not in (200, 409):
            raise SystemExit(f"approval failed: {r.status_code} {r.text[:300]}")
    print("hospitals approved by verification staff")

    r = c.post("/api/auth/register", json={"full_name": "Asha Demo (synthetic)",
                                          "email": "demo.patient@example.com", "password": pw,
                                          "role": "patient", "accept_terms": True})
    if r.status_code not in (201, 409):
        raise SystemExit(f"patient registration failed: {r.status_code} {r.text[:300]}")

    out = cli(a.backend_container, "invite-operator", "--email", "demo.operator@example.com",
              "--hospital", "SYN-P11-0001")
    token = re.search(r"(?:token|invite)=([A-Za-z0-9_\-]+)", out)
    if token:
        r = c.post("/api/auth/register/ambulance-operator",
                   json={"invitation_token": token.group(1), "full_name": "Ravi Crew (synthetic)",
                         "phone": "+91 97000 00002", "password": pw, "accept_terms": True})
        if r.status_code not in (201, 409):
            raise SystemExit(f"operator registration failed: {r.status_code} {r.text[:300]}")
    print("patient and operator accounts ready")

    admin = login(c, "demo.admin@example.com", pw)
    for kind, total, occupied in (("icu_bed", 10, 6), ("oxygen_bed", 20, 5)):
        c.post("/api/hospitals/me/resources", headers=admin,
               json={"resource_type": kind, "total_quantity": total,
                     "occupied_quantity": occupied, "change_reason": "Initial (synthetic)"})
    c.post("/api/hospitals/me/departments", headers=admin,
           json={"name": "Critical Care", "floor_or_location": "Block C"})
    r = c.post("/api/hospitals/me/ambulances", headers=admin,
               json={"ambulance_number": "SYN-AMB-001",
                     "vehicle_registration_number": "MH12 SY 0001", "ambulance_type": "als",
                     "capabilities": ["oxygen", "stretcher"]})
    ambulances = c.get("/api/hospitals/me/ambulances", headers=admin).json()
    ambulances = ambulances["items"] if isinstance(ambulances, dict) else ambulances
    amb = next(x for x in ambulances if x["ambulance_number"] == "SYN-AMB-001")
    ops = c.get("/api/hospitals/me/ambulance-operators", headers=admin).json()
    ops = ops["items"] if isinstance(ops, dict) else ops
    if ops:
        c.post(f"/api/hospitals/me/ambulances/{amb['id']}/crew", headers=admin,
               json={"operator_id": ops[0]["id"]})
    print(f"resources, department and ambulance ready (operators affiliated: {len(ops)})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
