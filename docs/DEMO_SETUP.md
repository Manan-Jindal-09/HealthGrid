# Demo setup (local development only)

Everything in the demo is **synthetic**: hospitals, capacities, staff, patients, ambulances and
requests are made up. Hospital and ambulance records carry `is_simulated = true` and names end
in "(synthetic)" or "(synthetic demo)". E-mail addresses use the reserved `example.com` domain.
Nothing here is real hospital capacity, and no resource is marked "verified" by the seed.

The seed scripts refuse to run when `ENVIRONMENT` is `staging` or `production`, and they never
run at application startup.

## 1. Start the local stack

```powershell
docker compose up -d                                   # PostgreSQL/PostGIS + Redis
cd backend
.\venv\Scripts\alembic.exe upgrade head
.\venv\Scripts\python.exe ..\database\seed_demo.py      # safe to rerun
.\venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

In a second terminal:

```powershell
cd frontend
npm run dev                                            # http://localhost:5173
```

`seed_demo.py` runs the hospital scenario from `seed_data.py` first: 8 synthetic hospitals
around Pune, approved by the demo verification account, each with an audit row. Then it adds:

| Record | Details |
|---|---|
| Verification staff | `demo.staff@example.com` |
| Hospital admin | `demo.admin@example.com`, admin of **Riverside Multispecialty (synthetic)** (`SYN-PUNE-001`) |
| Second hospital admin | `demo.admin2@example.com`, admin of **Deccan General (synthetic)** (`SYN-PUNE-002`), used to approve a destination change |
| Patient | `demo.patient@example.com` (profile city Pune) |
| Ambulance operator | `demo.operator@example.com`, in Riverside's fleet, off duty |
| Ambulances | `SYN-AMB-001` (ALS, oxygen, stretcher, cardiac monitor, defibrillator, crewed by the demo operator), `SYN-AMB-002` (BLS, no crew) |
| Emergency request | One ICU + oxygen request from the demo patient, waiting for Riverside's review |

**Demo password** for all five accounts: `HealthGrid-Demo-2026`. To use your own, set
`DEMO_PASSWORD` before the **first** run (`$env:DEMO_PASSWORD = "..."`). Existing demo accounts
keep their password. These credentials exist only in your local database. Never create them on
a shared or public server.

Re-apply the scenario quantities and update times (for fresh-looking demo data):

```powershell
.\venv\Scripts\python.exe ..\database\seed_data.py --refresh
```

## 2. Demo script (about 10 minutes)

Use two browser profiles, or one normal and one private window, so two roles can be signed in
at the same time.

1. **Hospital admin** (`demo.admin@example.com`): Dashboard → *Emergency requests*. The demo
   request is waiting. Open it. The patient-reported urgency is labelled as such. The consent
   snapshot shows only what the patient chose to share.
2. **Patient** (`demo.patient@example.com`): *My requests* → open the request. Status is "Waiting
   for hospital review", never "accepted".
3. Hospital: **Accept**. The patient's page changes to "Accepted by hospital" without a reload
   (WebSocket).
4. Hospital: *Resources* → change ICU beds. Patient: open the hospital's page → the count
   changes live, with freshness ("Updated just now") and verification ("Hospital-reported")
   shown separately.
5. Patient: *New emergency request* → ICU + oxygen → *Find hospitals*. The ranked
   recommendations show scores, reasons, warnings, the map and a comparison. Stale or unknown
   data is listed as provisional, never as confirmed.
6. Patient: on the accepted request, **Ask for an ambulance**. The hospital is told; nothing is
   dispatched automatically.
7. **Operator** (`demo.operator@example.com`): Dashboard → *Go on duty*.
8. Hospital: on the request, **Dispatch an ambulance** → choose `SYN-AMB-001` → *Dispatch*.
9. Operator: the assignment appears live → *Accept* → *Start* → *Start sharing location*. The
   browser asks for location permission. On a desktop without GPS the position comes from
   Wi-Fi or IP and can be inaccurate. The page shows the accuracy.
10. Patient: *Track ambulance*. The marker moves while the operator's device sends positions.
    If sending stops for 60 s, the page says the position is the last known one, not live.
11. **Destination change (Stage 9).** Patient (or operator): on the trip, *Destination* →
    **Request a different hospital** → choose *Deccan General (synthetic)* → give a reason →
    *Send request*. The trip still goes to Riverside: a request changes nothing by itself.
12. **Second hospital admin** (`demo.admin2@example.com`, Deccan General): *Destination
    requests* → the request shows a trip brief (no patient name, phone or coordinates) →
    **Approve** → confirm. The patient's and operator's trip pages switch to Deccan General
    live; the trip history records "Destination changed from … to …". Without OSRM the
    route card says no arrival time is shown and offers **Retry route**.
13. Operator: *Arrived at pickup → Patient on board → Depart → Arrived at hospital → Complete*.
    Each step appears on the patient's and both hospitals' pages (Deccan General may also
    record the arrival). After completion, location sharing stops and new positions are
    refused.
14. Hospital (Riverside): **Complete** the request.
15. Hospital (either): *Activity log* → the dispatch, trip status changes, location sharing
    start/stop, destination request, approval and destination update are listed with time,
    role, resource and request ID. Nothing can be edited or deleted.
16. **Verification staff** (`demo.staff@example.com`): *Verification* → hospital queue and
    resource verification queue (approve, reject with a reason, request changes), and
    *Verification activity* for the verification audit trail.

Without an OSRM server (`OSRM_BASE_URL` empty), distances are straight-line and no travel time
is shown. This is intentional: HealthGrid never invents an ETA.

### Nearby hospitals (Part 10)

1. **Patient**: *Nearby hospitals*. Allow the location prompt, or *Enter manually*
   `18.5204`, `73.8567` (Pune centre), radius 10 km.
2. The list shows the synthetic partners (green, "HealthGrid verified partner",
   hospital-reported availability) and two synthetic discovered hospitals ("Kothrud
   Community Hospital" and "Baner Road Hospital", labelled *synthetic, not on HealthGrid*,
   "Resource availability unknown"). The synthetic map record of Riverside is linked to the
   partner, so Riverside is listed once.
3. With `HOSPITAL_DISCOVERY_ENABLED=true` and internet access, the backend also loads real
   OpenStreetMap hospitals for the area in the background. The banner says "Looking for
   hospitals in public map data…" and the list updates by itself, usually within a minute.
   Without internet or with discovery disabled, the page still works with partners and the
   synthetic records.
4. Open a discovered hospital: public data and its source only, unknown fields shown as
   "Not recorded", no request button.
5. **Verification staff**: *Verification → Possible duplicates* (empty unless a map record
   resembles a registered hospital).

## 3. Reset the demo

The demo lives in your local development database. To start completely fresh, **delete the
local Docker volumes. This erases all local data, not only the demo data:**

```powershell
docker compose down -v
docker compose up -d
```

Then run the migrations and `seed_demo.py` again (section 1).
