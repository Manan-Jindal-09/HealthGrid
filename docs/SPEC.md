# HealthGrid — Complete Project Specification & Development Instructions

> Source of truth for project scope, provided by the project owner. All requirements
> are kept; formatting is normalised to Markdown and some bullet lists are condensed
> into sentences. Changes to scope require the owner's approval.

## 1. Project Identity

- **Project Name:** HealthGrid
- **Project Title:** Unified Healthcare Resource Intelligence & Emergency Coordination Platform
- **Project Type:** Full-Stack Web Application + Intelligent Algorithms + Geospatial Engineering + Real-Time Systems

**Primary Objective:**
HealthGrid is a centralized healthcare resource management and emergency coordination platform designed to connect patients with government and private hospitals through a unified digital ecosystem.

The platform allows hospitals to manage and update their available healthcare resources while enabling patients to discover suitable hospitals during medical emergencies.

It also integrates ambulance coordination, GPS tracking, geographical hospital discovery, intelligent hospital matching, and real-time resource synchronization.

The primary goal is to reduce the time required to identify suitable healthcare facilities during emergencies by providing reliable, updated resource availability and location-based hospital recommendations.

**IMPORTANT:** This project has ONLY TWO MAIN PORTALS:

1. Patient Portal (including ambulance coordination and operator functionality).
2. Hospital Portal.

There will be NO separate Admin Command Center, NO occupancy forecasting engine, and NO separate Notification Engine.

## 2. Core Concept and Working

HealthGrid operates through two interconnected portals sharing one centralized backend and database.

### A. Patient Portal

Patients can:

- Register and log in.
- Manage their profiles.
- Share their current location.
- Submit emergency requests.
- Specify required medical facilities.
- Search for nearby hospitals.
- View hospital resource availability.
- Get intelligent hospital recommendations.
- Compare hospitals based on medical capabilities, availability, distance, and travel time.
- Request ambulance assistance.
- Track assigned ambulances through GPS.
- View ambulance routes and estimated arrival times.
- Track emergency request status.
- View hospital acceptance or rejection status.

### B. Hospital Portal

Hospitals can:

- Register their hospital.
- Log in securely.
- Manage hospital profiles.
- Add departments.
- Add specialists and their availability.
- Manage general beds.
- Manage ICU beds.
- Manage ventilators.
- Manage oxygen support.
- Manage diagnostic equipment.
- Update resource availability.
- View resource history.
- Receive and review emergency requests.
- Accept or reject emergency requests.
- View patient emergency requirements relevant to the request.
- View incoming ambulance information.
- Coordinate expected patient arrivals.
- Update resource availability in real time.

### C. Ambulance Coordination

Ambulance coordination is integrated into the patient-side emergency workflow. It is NOT a separate full portal.

A lightweight, mobile-friendly ambulance operator interface will be included within the application, protected by an ambulance-operator role.

Features:

- Ambulance registration.
- Ambulance availability.
- Ambulance assignment.
- Live GPS location updates.
- Current destination.
- Route visualization.
- ETA calculation.
- Assignment status.
- Hospital arrival status.
- Destination change workflow.

The ambulance operator interface must remain separate from the patient experience in terms of permissions and screens, but it should be part of the same frontend application.

## 3. Final Project Modules

Divide the complete HealthGrid project into the following 7 major modules. Do not mix all the functionality into one large module. Each module must have clearly defined responsibilities, APIs, database requirements, frontend pages, backend logic, and testing requirements.

### Module 1: Authentication and User Management

**Purpose:** Provide secure authentication and authorization for all platform users.

User roles:

1. Patient
2. Hospital Admin
3. Ambulance Operator
4. Platform Verification Staff (limited verification permissions only, not a separate admin portal)

Features: user registration, user login, password hashing, JWT authentication, refresh token handling, role-based access control, protected routes, session management, profile management, hospital verification status, permission-based API access.

Important:

- A hospital must not be able to update another hospital's resources.
- A patient must not access hospital management APIs.
- An ambulance operator must only access their assigned ambulance operations.

Suggested APIs:

```
POST /api/auth/register
POST /api/auth/login
POST /api/auth/refresh
POST /api/auth/logout
GET  /api/auth/me
```

### Module 2: Hospital Management System

**Purpose:** Allow hospitals to register and manage their digital profiles.

Features: hospital registration, hospital profile, hospital name and address, contact information, latitude and longitude, hospital type (government/private), hospital verification, departments, specialist information, operating hours, emergency service availability, hospital resource overview.

Database entities: `hospitals`, `departments`, `specialists`, `hospital_verifications`.

Suggested APIs:

```
POST  /api/hospitals/register
GET   /api/hospitals/{id}
PATCH /api/hospitals/{id}
POST  /api/hospitals/{id}/departments
GET   /api/hospitals/{id}/departments
POST  /api/hospitals/{id}/specialists
GET   /api/hospitals/{id}/specialists
```

### Module 3: Healthcare Resource Management and Verification

**Purpose:** Allow hospitals to maintain accurate information about available medical resources.

Resources include: general beds, ICU beds, ventilators, oxygen support, diagnostic equipment, emergency facilities, other medical equipment.

Each resource must maintain: total quantity, occupied quantity, reserved quantity, available quantity, out-of-service quantity, last updated timestamp, update source, verification status.

Features:

1. Resource registration.
2. Resource updates.
3. Availability management.
4. Resource history.
5. Data freshness tracking.
6. Resource consistency validation.
7. Verification status.
8. Concurrent update protection.
9. Real-time synchronization.

**Resource verification engine.** The platform must distinguish between:

- Verified information.
- Hospital-reported information.
- Pending verification.
- Stale information.
- Unavailable/unknown information.

Data freshness should be determined using configurable thresholds. Example:

| Hospital | ICU availability | Last updated | Status |
|---|---|---|---|
| A | 5 | 1 minute ago | Fresh |
| B | 3 | 3 hours ago | Stale |
| C | 7 | — | Pending verification |

Do not automatically treat recently updated information as independently verified.

Suggested APIs:

```
POST  /api/resources
GET   /api/resources/{hospital_id}
PATCH /api/resources/{resource_id}
GET   /api/resources/{hospital_id}/history
GET   /api/resources/{hospital_id}/availability
```

### Module 4: Patient Emergency Request and Hospital Discovery

**Purpose:** Allow patients to submit emergency requests and discover suitable nearby hospitals.

Patient emergency request information: patient identifier, patient location, emergency category, required department, required specialist, ICU requirement, ventilator requirement, oxygen support requirement, other required facilities, emergency request status, request creation timestamp.

Features: emergency request form, location detection, manual location selection, nearby hospital search, hospital map, medical capability filtering, availability filtering, hospital comparison, ranked recommendations, hospital acceptance status.

The patient should be able to see: hospital name, distance, estimated travel time, available beds, ICU availability, required specialists, relevant facilities, resource data freshness, hospital verification status, matching score, explanation of why a hospital is recommended.

**Important:** The platform is not a clinical diagnostic system. Patients must not be asked to diagnose themselves or independently determine complex medical requirements. Emergency categorization and clinical requirements should follow a safe, qualified-personnel-approved workflow.

### Module 5: Intelligent Hospital Matching Engine

**Purpose:** Recommend the most suitable hospital based on emergency requirements, medical capabilities, resource availability, and geographical factors. This is one of the most important algorithmic components of HealthGrid. Do not implement this as a simple nearest-hospital search.

Stages:

1. **Requirement extraction** — receive the emergency requirements submitted through the patient workflow.
2. **Hard filtering** — remove hospitals that cannot satisfy mandatory requirements (e.g. ICU mandatory and zero available ICU beds → does not qualify).
3. **Suitability scoring** — using medical capability, resource availability, travel time, geographical distance, data freshness, verification reliability.

   Initial scoring model:

   ```
   Hospital Score = 0.35 × Medical Capability Score
                  + 0.25 × Resource Availability Score
                  + 0.20 × Travel Time Score
                  + 0.20 × Data Reliability Score
   ```

   All scores normalized between 0 and 100. These weights are initial configurable engineering assumptions, not medically validated parameters.
4. **Ranking** — rank suitable hospitals in descending order.
5. **Explanation** — display why each hospital was recommended or rejected.
6. **Dynamic re-evaluation** — if hospital availability changes, revalidate recommendations.

Advanced improvements: alternative hospital recommendations, load-aware ranking, resource freshness penalties, travel-time-based matching, recommendation explanations.

Use algorithmic scoring initially. Do not force machine learning into hospital matching without a defensible dataset and evaluation methodology.

### Module 6: Ambulance Coordination and Routing

**Purpose:** Connect patients, hospitals, and ambulances through an emergency coordination workflow.

Features:

1. Ambulance registration.
2. Ambulance availability status.
3. Ambulance operator authentication.
4. Ambulance assignment.
5. GPS tracking.
6. Live location updates.
7. Route calculation.
8. ETA calculation.
9. Hospital destination selection.
10. Ambulance status updates.
11. Hospital arrival coordination.
12. Alternative destination workflow.

Ambulance statuses: Available, Assigned, En Route to Patient, Patient Picked Up, En Route to Hospital, Arrived, Completed, Out of Service.

**GPS tracking:** the ambulance operator interface periodically sends location coordinates to the backend. The patient portal receives live location updates through WebSockets. The hospital portal receives relevant ambulance and expected-arrival information through the same real-time infrastructure.

**Routing:** use OpenStreetMap and OSRM. Leaflet displays ambulance location, patient location, destination hospital, route, ETA.

**Dynamic rerouting** — if a hospital becomes unavailable:

1. Revalidate its resource availability.
2. Identify alternative suitable hospitals.
3. Recalculate travel times.
4. Show alternatives to the dispatcher.
5. Obtain authorized confirmation before changing the destination.
6. Update the patient and hospital interfaces.

Do not autonomously make clinical destination decisions.

### Module 7: Real-Time Infrastructure and System Integration

**Purpose:** Connect the two portals and the ambulance operator interface.

Features: WebSocket connections, real-time resource synchronization, emergency request status synchronization, hospital acceptance updates, ambulance location updates, ambulance assignment status, data consistency, reconnection handling, audit logging.

Example — a hospital updates ICU availability from 5 to 2:

1. Hospital submits an update.
2. Backend validates the update.
3. Database transaction saves the update.
4. Resource history is recorded.
5. Matching results are revalidated where relevant.
6. WebSocket broadcasts the updated availability to authorized connected clients.
7. Patient and hospital interfaces update without manual refresh.

**IMPORTANT:** There is NO separate Notification Engine. Real-time communication is handled through WebSockets and the existing backend modules. Essential in-app status updates are still required.

## 4. Features Explicitly Excluded

Do not implement these features:

1. Separate Admin Command Center.
2. Hospital occupancy forecasting.
3. ICU occupancy forecasting.
4. Ventilator demand forecasting.
5. ML-based shortage prediction.
6. Separate Notification Engine.
7. District-wise government analytics dashboard.
8. Government-level resource monitoring.
9. Separate full ambulance portal.

Do not add these features without asking the project owner first. The project's scope should remain focused on the two portals, hospital matching, resource intelligence, and ambulance coordination.

## 5. Technical Stack

- **Frontend:** React.js, TypeScript, Tailwind CSS, React Router, Axios, React Leaflet, Leaflet, Recharts, Lucide React.
- **Backend:** Python, FastAPI, SQLAlchemy, Pydantic, Alembic, JWT authentication, WebSockets.
- **Database:** PostgreSQL, PostGIS.
- **Cache and real-time support:** Redis.
- **Maps and routing:** OpenStreetMap, Leaflet, OSRM.
- **Machine Learning:** not a mandatory core module in the revised scope. If an ML feature is proposed later, explain its purpose, data requirements, evaluation, and practical value before implementation. Do not introduce occupancy forecasting.
- **Healthcare interoperability:** HL7 FHIR integration-ready architecture.
- **DevOps:** Docker, Docker Compose, GitHub Actions, Git and GitHub.

## 6. Database Architecture

Design a proper relational database with foreign keys and constraints.

Required tables:

1. users
2. patients
3. hospitals
4. hospital_verifications
5. departments
6. specialists
7. resources
8. resource_history
9. emergency_requests
10. hospital_recommendations
11. hospital_emergency_responses
12. ambulances
13. ambulance_assignments
14. ambulance_locations
15. audit_logs

Requirements: proper primary and foreign keys, one-to-many relationships, unique constraints, indexes, geospatial indexes, transaction management, resource consistency constraints, appropriate timestamps, soft deletion where appropriate, data integrity.

Do not put all application data into one or two tables. Design an ER diagram before implementation. Use PostGIS geography or geometry types for hospital and ambulance coordinates. Use database transactions to prevent resource over-allocation.

## 7. Project Folder Structure

```
HealthGrid/
├── frontend/
│   └── src/
│       ├── components/
│       ├── pages/
│       │   ├── patient/
│       │   └── hospital/
│       ├── ambulance/
│       │   └── OperatorView/
│       ├── layouts/
│       ├── services/
│       ├── hooks/
│       ├── context/
│       └── App.tsx
├── backend/
│   └── app/
│       ├── main.py
│       ├── core/
│       │   ├── config.py
│       │   ├── security.py
│       │   └── permissions.py
│       ├── database/
│       │   ├── connection.py
│       │   └── models/
│       ├── modules/
│       │   ├── auth/
│       │   ├── patients/
│       │   ├── hospitals/
│       │   ├── resources/
│       │   ├── specialists/
│       │   ├── emergencies/
│       │   ├── matching/
│       │   ├── ambulances/
│       │   ├── routing/
│       │   └── audit/
│       ├── websocket/
│       └── tests/
├── database/
│   ├── schema.sql
│   └── seed_data.py
├── docs/
│   ├── architecture.md
│   ├── database_design.md
│   └── api_documentation.md
├── docker-compose.yml
├── .env.example
├── .gitignore
└── README.md
```

Keep modules independent and maintain clear separation of responsibilities.

## 8. System Architecture

```
PATIENT PORTAL
      |
      v
SHARED FASTAPI BACKEND
      |-- Authentication Module
      |-- Patient Module
      |-- Hospital Management Module
      |-- Resource Management Module
      |-- Resource Verification Module
      |-- Emergency Request Module
      |-- Hospital Matching Engine
      |-- Ambulance Coordination Module
      |-- Routing Module
      |-- WebSocket Infrastructure
      v
POSTGRESQL + POSTGIS + REDIS
      ^
      |
HOSPITAL PORTAL
```

Ambulance Operator View: uses the shared backend, has a separate ambulance-operator role, sends GPS coordinates, receives assignments, shares status with the patient and hospital interfaces.

There must be a single shared backend and database. Use a modular monolith initially. Do not start with microservices.

## 9. Development Roadmap

| Stage | Scope | Deliverable |
|---|---|---|
| 1 — Project Foundation | GitHub repo, React frontend, FastAPI backend, PostgreSQL, environment variables, schema design, initial backend structure | Frontend and backend running successfully |
| 2 — Authentication | Registration, login, JWT, password hashing, role-based access, protected frontend routes and backend APIs | Patients, hospitals and ambulance operators log in with appropriate permissions |
| 3 — Hospital Portal | Hospital registration, verification workflow, profile, departments, specialists, resources, resource history | Hospitals can manage their healthcare resources |
| 4 — Patient Portal | Patient registration, profile, location selection, emergency request form, hospital discovery, resource display, comparison | Patients can search and discover suitable hospitals |
| 5 — Real-Time Infrastructure | WebSockets, live resource updates, data freshness, verification, emergency status sync, audit logging | Both portals remain synchronized |
| 6 — Intelligent Hospital Matching | Requirement filtering, capability matching, availability checks, scoring, ranking, distance, ETA, explanations | Patients receive ranked suitable hospital recommendations |
| 7 — Ambulance Coordination | Ambulance registration, operator interface, assignment, GPS, live tracking, OSRM, route visualization, ETA, alternative hospital workflow | Complete patient-to-hospital ambulance coordination |
| 8 — Testing and Deployment | Backend unit tests, API integration tests, frontend tests, WebSocket tests, DB consistency tests, security testing, Docker, GitHub Actions, deployment, README, demo video | Complete working and deployable application |

## 10. Required End-to-End Demonstration

1. A hospital registers on HealthGrid.
2. The hospital completes its profile.
3. The hospital adds its departments and specialists.
4. The hospital updates general beds, ICU beds, ventilators, and other resources.
5. Resource information becomes accessible through the patient portal with clear freshness and verification labels.
6. A patient registers and logs in.
7. The patient shares their location.
8. The patient submits an emergency request.
9. The matching engine identifies hospitals satisfying mandatory requirements.
10. Suitable hospitals are ranked based on capability, availability, reliability, and travel time.
11. The patient views recommended hospitals on an interactive map.
12. The patient selects a suitable hospital or follows the approved dispatch workflow.
13. Ambulance assistance is requested.
14. An ambulance operator receives an assignment.
15. The operator shares live GPS coordinates.
16. The patient tracks the ambulance.
17. The destination hospital receives the relevant emergency and ETA information.
18. The hospital confirms its ability to accommodate the patient.
19. The ambulance arrives.
20. The request and ambulance assignment are marked completed.

The demonstration must use synthetic hospital, patient, and ambulance data. Clearly identify simulated information. Never claim to have real hospital integrations or verified live capacity unless those integrations have actually been implemented.

## 11. Development Rules

1. **Follow the module structure.** Develop module by module; complete and test one module before the next.
2. **Explain before coding.** What the module does, why, how, connections, technologies, files, tables, APIs.
3. **Provide complete code.** Exact file paths, all imports, dependencies, terminal commands, how to run and test.
4. **Do not assume anything.** State which directory/file; say what to replace when modifying.
5. **Teach while building.** REST, HTTP methods, JWT, SQLAlchemy, relationships, PostgreSQL, PostGIS, React components, state management, WebSockets, async, matching algorithms, GPS tracking, routing algorithms.
6. **Test every feature.** How to run, how to test, expected output, common errors, debugging steps. A module is not complete until tested.
7. **Maintain project consistency.** Remember structure, schema, APIs, names, models and decisions; do not rewrite working code unnecessarily.
8. **Professional code quality.** Clean architecture, modular code, naming, input validation, error handling, secure auth, transactions, API docs, reusable components, environment configuration.
9. **Do not overengineer.** Modular monolith; no Kubernetes, Kafka, microservices, complex cloud infrastructure, unnecessary AI models, or separate notification systems without a genuine requirement and approval.
10. **Do not change project scope.** Two portals; operator functionality integrated; no admin command center, no forecasting, no notification engine.
11. **Use synthetic data initially.** Realistic synthetic hospitals, beds, ICU, ventilators, specialists, patients, ambulances, emergency requests — clearly labelled. Architecture ready for real hospital APIs and HL7 FHIR.
12. **Track development progress.** Maintain a checklist (docs/PROGRESS.md): completed, current, pending, bugs, decisions, next task.
13. **Work in small, complete tasks.** Explain → implement → run → test → fix → mark complete → move forward.

Objective: not a prototype of disconnected screens, but a properly integrated, functional, secure and deployable full-stack healthcare coordination platform.

## 12. Implementation Notes (added during development)

These notes record how requirements were realised. They refine the specification without
changing its scope. Details live in `docs/architecture.md` and `docs/api_documentation.md`.

### Module 1 — Authentication and User Management (Stage 2, complete)

- All suggested APIs exist (`/api/auth/register`, `/login`, `/refresh`, `/logout`, `/me`),
  plus profile management (`GET/PATCH /api/users/me`, `GET /api/patients/me`), password
  change, a password-reset workflow and controlled operator onboarding.
- Access tokens last 15 minutes and are kept in browser memory; refresh tokens last 7 days,
  live in an HttpOnly cookie, rotate on every use and are tracked in Redis with reuse
  detection.
- **Public registration is patient-only.** No one can give themselves a privileged role.
- **Hospital admin registration is implemented in Stage 3**, together with the hospitals
  table: one transaction creates a new hospital (pending verification) and its first
  administrator. Stage 2 does not create placeholder hospitals, and a registration can
  never claim an existing hospital.
- **Ambulance operators** join through single-use invitations issued from the command-line
  tool. Stage 7 links each operator to an approved ambulance registration.
- **Verification staff** accounts are created only with the command-line tool. They get a
  limited verification area (`/hospital/verify`), not an admin portal.
- **Password reset:** no email service is configured yet. In development the reset link is
  shown on screen and labelled "no email was sent"; this is disabled outside development.

### Module 4 — Patient emergency requests and hospital discovery (Stage 4, complete)

- Patient Portal: dashboard, profile (with completion hint; medical details optional),
  hospital search with filters and distance, hospital details, OpenStreetMap map, guided
  7-step request form, request list and tracking with cancellation.
- Request statuses: submitted, pending_hospital_review, accepted, declined, cancelled,
  completed, expired. Priority is self-reported and labelled as such everywhere.
- Hospitals review requests sent to them (accept with note, decline with reason, complete).
- No automatic hospital matching, recommendation, triage or ambulance dispatch in Stage 4
  (recommendations arrived in Stage 6; dispatch is Stage 7). Polling was replaced by the
  Stage 5 WebSocket layer.

### Modules 2 and 3 — Hospitals, verification and resources (Stage 3, complete)

- Hospital registration (`POST /api/auth/register/hospital`) creates a new hospital
  (pending) and its first administrator in one transaction; registration numbers are unique.
- Verification states are `pending, under_review, approved, rejected, changes_requested`
  (the spec's "hospital_verifications" is realised as the append-only
  `hospital_verification_reviews` history). Verification staff work in a limited
  `/verification` area, not an admin portal.
- Resources use a fixed catalogue of 18 types in 7 categories (the 6 required categories
  plus "other equipment"). Emergency facilities are tracked by operational status, not as
  beds. Each resource keeps total/occupied/reserved/out-of-service; `available` is generated
  by the database.
- Resource verification covers capacity; freshness is computed separately from
  `last_updated_at` with configurable thresholds (30 and 120 minutes by default).
- Every resource change is recorded in `healthcare_resource_history` (append-only).
- Concurrent updates are protected by row locks plus optimistic versions (409 on conflict).
- Not built (by design): specialist weekly schedules, appointment booking, ownership
  transfer between administrators.

### Module 7 — Real-time infrastructure (Stage 5, complete)

- WebSockets on `/api/ws` with Redis Pub/Sub fan-out inside the monolith; no notification
  engine. Events are published only after the database commit and carry minimal,
  per-audience data; REST stays the source of truth and clients resynchronise after every
  reconnect (no guaranteed delivery is claimed).
- Authentication uses a single-use 30-second ticket obtained with the normal access token;
  subscriptions are authorised on the server with the same ownership rules as REST.
- The spec's example (ICU 5 → 2) works end to end: validate → transaction → history →
  commit → event → authorised patient and hospital pages update without refresh. Step 5
  (matching revalidation) arrives with Stage 6.
- Audit logging is provided by the append-only per-domain history tables; a generic
  `audit_logs` table is pending the owner's decision.
- Details: `docs/realtime.md`.

### Module 5 — Intelligent hospital matching (Stage 6, complete)

- Five stages as specified: requirement extraction (centralised mapping with aliases), hard
  filtering (approved/active, required resources, department, on-duty/on-call specialist,
  emergency services, radius), weighted 0–100 scoring, deterministic ranking, explanations.
- The spec's 4-weight example (capability 35, availability 25, travel time 20, reliability 20)
  was refined by the Stage 6 brief into six configurable dimensions: availability 35,
  distance 25, freshness 15, verification 10, department/specialist 10, emergency 5. Travel
  time is shown when OSRM is configured but not scored (it is only computed for a shortlist).
- Stale, unknown or disputed availability is never treated as confirmed: such hospitals are
  listed separately as provisional (or excluded, by configuration).
- Dynamic re-evaluation: the recommendation page is told live when a listed or excluded
  hospital's resources change and offers a refresh; it does not re-run on its own.
- The patient selects the hospital through the existing request workflow; no automatic
  assignment or acceptance. Every run is stored append-only (`hospital_matching_runs`).
- Details: `docs/matching-engine.md`.

### Module 6 — Ambulance coordination and routing (Stage 7, complete except destination change)

- Operators join by single-use invitation, attached to a hospital fleet
  (`invite-operator --hospital`). The spec's "approved ambulance registration" is realised as
  the hospital's own fleet: the hospital registers ambulances and picks the crew. There is no
  public operator registration and no separate ambulance portal; the operator view is a
  role-protected area of the same app.
- Statuses: the spec's eight ambulance statuses map to the assignment state machine
  (pending_operator_acceptance, accepted, rejected, en_route_to_pickup, arrived_at_pickup,
  patient_onboard, en_route_to_hospital, arrived_at_hospital, completed, cancelled) and the
  derived ambulance statuses (available, assigned, en_route_to_pickup, at_pickup,
  transporting, at_hospital, out_of_service).
- Assignment is an explicit hospital decision for an accepted request (the patient can only
  ask), never automatic. The operator accepts or rejects; one active trip per ambulance,
  operator and request.
- GPS: the operator's browser sends positions only after they start sharing on an accepted
  trip. The server validates, orders and rate-limits them, keeps a thinned 30-day history,
  and pushes positions over the Stage 5 WebSocket to trip participants only.
- Routing: OSRM route and ETA when `OSRM_BASE_URL` is configured; otherwise straight-line
  distances and no ETA. Never traffic-aware, never invented.
- **Not built yet:** the alternative/destination-change workflow (spec Module 6, item 12, and
  the dynamic rerouting steps). Today a hospital cancels the trip before pickup and the
  request goes through the normal flow again. Needs the owner's decision.
- Details: `docs/ambulance-coordination.md`.
