# Audit logging (Stage 9)

HealthGrid keeps two separate records:

| | Application logs | Audit log |
|---|---|---|
| Purpose | Technical diagnostics (errors, latency, request ids) | Operational and security accountability: who did what, when, to which record |
| Where | stdout, JSON lines (`healthgrid.*` loggers, docs/LOGGING_AND_MONITORING.md) | PostgreSQL table `audit_logs` |
| Lifetime | Container log rotation | Permanent (append-only) |
| Readers | Operators with server access | Hospital admins (own hospital), verification staff (verification events), operators via the CLI |

The domain history tables stay as they are, as the detailed timelines of their own
records: `resource_history`, `resource_verification_events`,
`hospital_verification_reviews`, `emergency_request_history` and
`ambulance_assignment_history`. `audit_logs` is the single cross-module index of
important actions. It points to those records by `resource_type` and `resource_id`.

## 1. Schema (migration 0007)

| Column | Type | Notes |
|---|---|---|
| `id` | bigint identity | Monotonic. Used as the tie-breaker for ordering |
| `actor_user_id` | uuid, nullable | **No foreign key.** History survives account deletion. `NULL` = system action (expiry, automatic supersede) or an unknown account |
| `actor_role` | `user_role`, nullable | The role at the time of the action |
| `action` | varchar(64) | `<area>.<verb>`, from `modules/audit/actions.py` |
| `resource_type`, `resource_id` | varchar | For example `resource` / uuid |
| `hospital_ids` | uuid[] (GIN index) | Every hospital the event concerns; used for hospital-level read scope |
| `outcome` | `success` \| `failure` | |
| `description` | text (≤ 300) | A short summary written by the server. Never user free text |
| `metadata` | jsonb | Guarded safe values (§3) |
| `request_id` | varchar(64) | From `X-Request-ID` (`RequestContextMiddleware`), so an event can be matched with the application log line |
| `ip_address`, `user_agent` | inet, varchar(200) | **Authentication and registration events only**. Never returned by the web API |
| `created_at` | timestamptz | |

Indexes:
- `created_at`
- `(actor_user_id, created_at)`
- `(action, created_at)`
- `(resource_type, resource_id)`
- `request_id`
- GIN on `hospital_ids`

**Append-only.** The trigger `trg_audit_logs_append_only` runs the existing
`reject_audit_modification()` from migration 0003, so any `UPDATE` or `DELETE` fails
inside PostgreSQL. The API has no update or delete endpoint (405). This guards against
application mistakes. It is **not** tamper-proof: a database superuser can still drop
the trigger, `TRUNCATE`, or restore an older backup. Real tamper evidence would need
external, write-once storage or hash chaining, which is not implemented.

## 2. Recorded events

| Area | Actions | Transaction |
|---|---|---|
| Authentication | `auth.login_succeeded`, `auth.patient_registered`, `auth.operator_registered`, `auth.password_changed`, `auth.password_reset_completed` | same transaction as the change |
| | `auth.login_failed` (cause: `unknown_account`, `wrong_password`, `account_inactive`), `auth.logout`, `auth.refresh_token_reused` | **own** short transaction (`record_separately`): the request itself fails or writes nothing |
| | `auth.verification_staff_created`, `auth.account_activated`, `auth.account_deactivated` | same transaction (CLI) |
| Hospitals | `hospital.registered`, `hospital.profile_updated` (changed field names only), `hospital.resubmitted`, `hospital.verification_reviewed` | same |
| Resources | `resource.created`, `resource.availability_updated` (before/after counts, version, verification reset), `resource.details_updated`, `resource.deactivated`, `resource.reactivated`, `resource.verification_requested`, `resource.verification_reviewed` | same |
| Emergency requests | `emergency.created` (type, patient-reported priority, categories), `emergency.hospital_selected`, `.accepted`, `.declined`, `.cancelled`, `.completed`, `.expired` (system) | same (every status change goes through `_transition`) |
| Matching | `matching.run_generated` (config version and counts) | same as the stored run |
| Ambulance | `ambulance.dispatched`, `ambulance.assignment_status_changed`, `ambulance.tracking_started` (first accepted fix), `ambulance.tracking_stopped`, `ambulance.destination_updated` | same |
| Destination changes | `destination_change.requested`, `.approved`, `.rejected`, `.cancelled`, `.superseded` | same |
| Discovered hospitals (Part 10) | `discovery.hospital_linked` (system), `discovery.possible_duplicate` (system), `discovery.link_confirmed`, `discovery.link_dismissed`, `discovery.record_disputed` (verification staff); scoped to the registered hospital; readable by verification staff | same |

Not recorded:
- individual GPS fixes (only tracking start and stop)
- reads (page views)
- free-text reasons and notes (they stay on their domain rows)

## 3. Privacy guard

`modules/audit/service.py::sanitize_metadata` raises `ValueError` if a metadata key
contains any of: `password`, `token`, `secret`, `hash`, `cookie`, `authorization`,
`ticket`, `phone`, `email`, `description`, `symptom`, `medical`, `note`, `reason`,
`latitude`, `longitude`, `location`, `coordinate`, `address`.

It also refuses:
- strings longer than 200 characters
- lists longer than 25 items
- nesting deeper than 3 levels
- metadata larger than 4 KB

A refusal is a programming error and fails the request, and the tests catch it. Data is
never silently stored.

- Failed logins store a 16-hex **SHA-256 fingerprint** of the e-mail address
  (`account_fingerprint`). Attempts on one account can be correlated without storing the
  address. Passwords never reach the audit code.
- Emergency events store status, request type, patient-reported priority and resource
  categories. They never store the description, symptoms, phone, address, coordinates or
  shared medical data.
- Actors are shown by **role label**, not by name ("You" for the viewer's own actions).

## 4. Failure behaviour

- `record()` adds the row to the caller's session. If the business transaction rolls
  back, the audit row rolls back too, so **a failed business transaction never leaves a
  success event** (`test_failed_business_transaction_writes_no_success_event`). If the
  audit insert fails, the whole business change fails. It is never silently dropped.
- `record_separately()` (failed login, logout, refresh reuse) returns `False` and logs
  `healthgrid.audit` at ERROR level when its insert fails. The caller never claims the
  event was recorded.

## 5. Access

`GET /api/audit-logs`, newest first, `Page[AuditEntry]`.

Filters:
- `actor_user_id`
- `action`
- `resource_type`
- `resource_id`
- `request_id`
- `date_from` / `date_to` (inclusive days)
- `page`
- `page_size` (max 100; 101 → 422)

| Role | Permission | Scope |
|---|---|---|
| Hospital admin | `audit:read_hospital` | Rows whose `hospital_ids` contains their hospital |
| Verification staff | `audit:read_verification` | Hospital registration/resubmission/verification and resource verification events |
| Patient, ambulance operator | — | 403 |
| Anyone | — | Account and session events (`auth.*`) are **never** returned by the web API |

Operators with server access read everything, including `auth.*`, IP address and user
agent, through the CLI:

```powershell
cd backend
.\venv\Scripts\python.exe -m app.cli audit-log --action auth.login_failed --limit 50
```

UI:
- **Hospital Portal → Activity log** (`/hospital/activity`)
- **Verification → Verification activity** (`/verification/activity`)

Both show the date, the action, the actor role label, the resource, the request ID, an
outcome badge and the safe details. They are read-only and filterable. There is no
admin command centre.

## 6. Retention

Rows are kept indefinitely. The application has no purge path: append-only means even
retention deletes need a deliberate, privileged database operation. Before production,
the owner must decide a retention period, for example per the applicable
health-data/IT law. An approved purge would then need a migration that temporarily
disables the trigger inside one audited transaction. Backups (`scripts/backup-db.*`)
include `audit_logs`.

## 7. Adding a new event

1. Add the action to `AuditAction` in `backend/app/modules/audit/actions.py`, as
   `<area>.<past_tense_verb>`. If verification staff should see it, add it to
   `VERIFICATION_ACTIONS`. If it is an account or session event, it belongs in
   `SECURITY_ACTIONS` (the `auth.*` prefix).
2. In the service, before `db.commit()`, call:

   ```python
   audit.record(
       db,
       AuditAction.SOMETHING_HAPPENED,
       actor=user,                      # or None for a system action
       resource_type="resource",
       resource_id=thing.id,
       hospital_ids=(thing.hospital_id,),   # every hospital that may read it
       description="Short server-written summary.",
       metadata={"status": "...", "version": thing.version},  # ids, statuses, counts
   )
   ```

   Use `record_separately` only when the event must survive a failing request.
3. Put only ids, enum values, counts and short labels in the metadata. Never put free
   text, contact details or coordinates there; the guard will refuse them.
4. Add a label in `frontend/src/types/audit.ts` (`AUDIT_ACTION_LABELS`), and a filter
   entry if it is useful.
5. Add a test in `backend/app/tests/test_audit.py` (event written, scope, no sensitive
   data).

## 8. Tests

- `backend/app/tests/test_audit.py` (22 tests):
  - login success/failure recorded safely
  - password change and logout
  - business events with hospital scope and before/after values
  - a failed transaction writes no success event; rollback
  - sensitive metadata refused (7 cases)
  - hospital-only scope and cross-hospital denial
  - verification scope
  - patient and operator 403, anonymous 401
  - filters, pagination and the page-size limit
  - request id stored
  - no update or delete through the API (405) or SQL (trigger)
  - account deletion keeps history
  - system events have no actor
- `test_journeys.py::test_journey_audit_history`: an end-to-end journey; the hospital's
  log contains the expected events and no patient text or coordinates.
- `test_destination_changes.py::test_destination_change_is_audited_and_history_is_append_only`.
- `frontend/src/pages/hospital/DestinationAudit.test.tsx` (Activity log: list, filter,
  read-only, empty state, role guard).
