"""Matching service: loads facts from the database with a fixed number of queries,
runs the pure engine, adds optional ETAs, stores the run and returns the result.

Query plan (independent of the number of hospitals):
  1 patient, 1 request, 1 candidate hospitals (PostGIS radius + filters, nearest
  first, capped), 1 resources of the needed types, 0-2 departments/specialists,
  1 insert of the run.
"""

import logging
import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import rate_limit
from app.core.config import get_settings
from app.core.exceptions import ConflictError, NotFoundError
from app.core.geo import geography_point
from app.database.models import (
    ACTIVE_STATUSES,
    Department,
    EmergencyRequest,
    EmergencyRequestStatus,
    HealthcareResource,
    Hospital,
    HospitalMatchingRun,
    HospitalVerificationStatus,
    Specialist,
    User,
)
from app.modules.audit import service as audit
from app.modules.audit.actions import AuditAction
from app.modules.discovery import service as discovery_service
from app.modules.matching import distance, engine
from app.modules.matching.config import (
    ALGORITHM_VERSION,
    DIMENSION_LABELS,
    MAX_EXCLUDED_LISTED,
    MatchingConfig,
    config_version,
    load_config,
)
from app.modules.matching.requirements import (
    MATCHABLE_TYPES,
    extract_requirements,
    normalize_resource_type,
)
from app.modules.matching.schemas import (
    CriteriaOut,
    DepartmentMatchOut,
    DiscoveryInfo,
    DistanceInfo,
    EtaInfo,
    ExcludedHospital,
    MatchedHospital,
    MatchingRequest,
    MatchingResult,
    Recommendation,
    RequirementMatch,
    RequirementOut,
    RoutingInfo,
    ScoreDimension,
    UnregisteredNearby,
)
from app.modules.matching.scoring import effective_weights
from app.modules.matching.types import (
    Criteria,
    Evaluation,
    HospitalFacts,
    ResourceFacts,
    SpecialistFacts,
)
from app.modules.patients.service import get_patient

logger = logging.getLogger(__name__)

BASE_LIMITATIONS = [
    "For life-threatening emergencies, contact your local emergency services immediately. "
    "HealthGrid does not replace emergency medical care.",
    "Scores show how well the hospitals' reported data matches your request. They are not "
    "a medical assessment and do not predict treatment outcomes.",
    "Availability is reported by hospitals and can change at any time. A recommendation "
    "does not guarantee admission, a bed on arrival or acceptance of the request.",
    "Distances are straight-line distances, not road distances.",
]


def _not_found() -> NotFoundError:
    return NotFoundError("Emergency request not found.", code="emergency_request_not_found")


def _own_request(db: Session, user: User, request_id: uuid.UUID) -> EmergencyRequest:
    patient = get_patient(db, user.id)
    request = db.scalar(
        select(EmergencyRequest).where(
            EmergencyRequest.id == request_id, EmergencyRequest.patient_id == patient.id
        )
    )
    if request is None:  # other patients' requests look exactly like unknown ids
        raise _not_found()
    return request


def _criteria(request: EmergencyRequest, data: MatchingRequest) -> tuple[Criteria, list[str]]:
    extra = [normalize_resource_type(value) for value in data.resource_types]
    requirements, notes = extract_requirements(
        request.request_type, list(request.required_resources), extra
    )
    return (
        Criteria(
            requirements=tuple(requirements),
            department=data.department,
            specialization=data.specialization,
            emergency_services_only=data.emergency_services_only,
        ),
        notes,
    )


def _load_hospitals(
    db: Session,
    criteria: Criteria,
    data: MatchingRequest,
    latitude: float,
    longitude: float,
    radius_km: float,
    config: MatchingConfig,
) -> list[HospitalFacts]:
    metres = distance.distance_expr(latitude, longitude)
    statement = select(Hospital, metres.label("distance_m")).where(
        Hospital.verification_status == HospitalVerificationStatus.APPROVED,
        Hospital.is_active,
        func.ST_DWithin(Hospital.location, geography_point(latitude, longitude), radius_km * 1000),
    )
    if data.hospital_types:
        statement = statement.where(Hospital.hospital_type.in_(data.hospital_types))
    if data.ownership_types:
        statement = statement.where(Hospital.ownership_type.in_(data.ownership_types))
    if data.emergency_services_only:
        statement = statement.where(Hospital.emergency_services_available)
    rows = db.execute(statement.order_by(metres, Hospital.id).limit(config.candidate_limit)).all()
    ids = [hospital.id for hospital, _ in rows]
    if not ids:
        return []

    needed = {t for r in criteria.requirements for t in r.resource_types} & MATCHABLE_TYPES
    resources: dict[uuid.UUID, list[ResourceFacts]] = {}
    if needed:
        for r in db.scalars(
            select(HealthcareResource).where(
                HealthcareResource.hospital_id.in_(ids),
                HealthcareResource.is_active,
                HealthcareResource.resource_type.in_(needed),
            )
        ):
            resources.setdefault(r.hospital_id, []).append(
                ResourceFacts(
                    id=r.id,
                    resource_type=r.resource_type,
                    category=r.category,
                    tracking_mode=r.tracking_mode,
                    name=r.resource_name,
                    unit=r.unit,
                    total_quantity=r.total_quantity,
                    available_quantity=r.available_quantity,
                    operational_status=r.operational_status,
                    verification_status=r.verification_status,
                    last_updated_at=r.last_updated_at,
                    version=r.version,
                )
            )
    departments: dict[uuid.UUID, list[str]] = {}
    if criteria.department:
        for hospital_id, name in db.execute(
            select(Department.hospital_id, Department.name).where(
                Department.hospital_id.in_(ids),
                Department.is_active,
                Department.deleted_at.is_(None),
            )
        ):
            departments.setdefault(hospital_id, []).append(name)
    specialists: dict[uuid.UUID, list[SpecialistFacts]] = {}
    if criteria.specialization:
        for hospital_id, specialization, department, availability in db.execute(
            select(
                Specialist.hospital_id,
                Specialist.specialization,
                Department.name,
                Specialist.availability_status,
            )
            .join(Department, Department.id == Specialist.department_id)
            .where(
                Specialist.hospital_id.in_(ids),
                Specialist.is_active,
                Specialist.deleted_at.is_(None),
                Department.is_active,
                Department.deleted_at.is_(None),
            )
        ):
            specialists.setdefault(hospital_id, []).append(
                SpecialistFacts(specialization, department, availability)
            )
    return [
        HospitalFacts(
            id=h.id,
            name=h.name,
            hospital_type=h.hospital_type,
            ownership_type=h.ownership_type,
            city=h.city,
            address_line=h.address_line,
            latitude=h.latitude,
            longitude=h.longitude,
            emergency_services_available=h.emergency_services_available,
            distance_km=round(metres_value / 1000, 2) if metres_value is not None else None,
            resources=tuple(sorted(resources.get(h.id, []), key=lambda r: str(r.id))),
            departments=tuple(sorted(departments.get(h.id, []))),
            specialists=tuple(specialists.get(h.id, [])),
        )
        for h, metres_value in rows
    ]


def _recommendation(
    evaluation: Evaluation, config: MatchingConfig, eta: EtaInfo | None
) -> Recommendation:
    hospital = evaluation.hospital
    weights = effective_weights(evaluation.scores, config)
    department = evaluation.department
    return Recommendation(
        rank=evaluation.rank or 0,
        eligibility_status=evaluation.eligibility.value,  # type: ignore[arg-type]
        hospital=MatchedHospital(
            id=hospital.id,
            name=hospital.name,
            hospital_type=hospital.hospital_type,
            ownership_type=hospital.ownership_type,
            city=hospital.city,
            address_line=hospital.address_line,
            latitude=hospital.latitude,
            longitude=hospital.longitude,
            emergency_services_available=hospital.emergency_services_available,
        ),
        overall_score=evaluation.overall_score,
        distance=DistanceInfo(
            distance_km=hospital.distance_km,
            source="postgis" if hospital.distance_km is not None else None,
        ),
        eta=eta,
        score_breakdown=[
            ScoreDimension(
                key=key,
                label=DIMENSION_LABELS[key],
                score=round(score, 1) if score is not None else None,
                weight=config.weights[key],
                effective_weight=round(weights[key], 4),
            )
            for key, score in evaluation.scores.items()
        ],
        requirements=[
            RequirementMatch(
                key=item.requirement.key,
                label=item.requirement.label,
                category=item.requirement.category,
                state=item.state.value,  # type: ignore[arg-type]
                freshness_status=item.freshness,
                **(
                    {
                        "resource_id": item.resource.id,
                        "resource_name": item.resource.name,
                        "resource_type": item.resource.resource_type,
                        "tracking_mode": item.resource.tracking_mode,
                        "available_quantity": item.resource.available_quantity,
                        "total_quantity": item.resource.total_quantity,
                        "unit": item.resource.unit,
                        "operational_status": item.resource.operational_status,
                        "verification_status": item.resource.verification_status,
                        "last_updated_at": item.resource.last_updated_at,
                        "version": item.resource.version,
                    }
                    if item.resource
                    else {}
                ),
            )
            for item in evaluation.requirements
        ],
        department_match=DepartmentMatchOut(
            requested_department=department.requested_department,
            matched_department=department.matched_department,
            requested_specialization=department.requested_specialization,
            specialists_on_duty=department.specialists_on_duty,
            specialists_on_call=department.specialists_on_call,
        )
        if department
        else None,
        matching_reasons=evaluation.reasons,
        warnings=evaluation.warnings,
    )


def run_matching(db: Session, user: User, data: MatchingRequest) -> MatchingResult:
    settings = get_settings()
    rate_limit.hit(
        "matching", str(user.id), limit=settings.matching_runs_per_10_minutes, window_seconds=600
    )
    request = _own_request(db, user, data.emergency_request_id)
    if request.status not in ACTIVE_STATUSES:
        raise ConflictError(
            "Recommendations are available only for open requests.",
            code="matching_not_available",
            details={"current_status": request.status.value},
        )
    config = load_config()
    criteria, notes = _criteria(request, data)
    radius_km = min(data.max_radius_km or config.default_radius_km, config.max_radius_km)
    limit = min(data.limit or config.default_results, config.max_results)
    now = datetime.now(UTC)

    hospitals = _load_hospitals(
        db, criteria, data, request.latitude, request.longitude, radius_km, config
    )
    outcome = engine.match(criteria, hospitals, config, now)
    eligible = outcome.eligible[:limit]
    provisional = outcome.provisional[:limit]

    shortlist = [
        (e.hospital.id, e.hospital.latitude, e.hospital.longitude)
        for e in [*eligible, *provisional]
    ]
    routes = distance.estimate_routes((request.latitude, request.longitude), shortlist)

    def eta_for(evaluation: Evaluation) -> EtaInfo | None:
        estimate = routes.get(evaluation.hospital.id)
        if estimate is None:
            return None
        return EtaInfo(
            duration_minutes=estimate.duration_minutes,
            route_distance_km=estimate.distance_km,
        )

    routing_on = distance.routing_enabled()
    limitations = list(BASE_LIMITATIONS)
    if routing_on:
        limitations.append(
            "Travel times are OSRM road-network estimates without live traffic, shown for "
            "the top results only."
        )
    else:
        limitations.append("Travel time estimates are unavailable (routing is not configured).")
    if len(hospitals) >= config.candidate_limit:
        limitations.append(
            f"Only the {config.candidate_limit} nearest hospitals in the radius were compared."
        )
    limitations.extend(notes)

    # Part 10: hospitals near the request that are not on HealthGrid. Listed, never scored.
    unregistered, provider = discovery_service.nearby_unregistered(
        db, request.latitude, request.longitude, radius_km
    )
    if unregistered:
        limitations.append(
            "Hospitals found in OpenStreetMap that are not on HealthGrid are listed "
            "separately: their resource availability is unknown and they cannot receive a "
            "request through HealthGrid."
        )

    recommendation_id = uuid.uuid4()
    version = config_version(config)
    result = MatchingResult(
        recommendation_id=recommendation_id,
        emergency_request_id=request.id,
        request_number=request.request_number,
        request_status=request.status,
        selectable=request.status is EmergencyRequestStatus.SUBMITTED,
        generated_at=now,
        algorithm_version=ALGORITHM_VERSION,
        config_version=version,
        criteria=CriteriaOut(
            requirements=[
                RequirementOut(
                    key=r.key,
                    label=r.label,
                    category=r.category,
                    resource_types=sorted(r.resource_types, key=lambda t: t.value),
                    source=r.source,
                )
                for r in criteria.requirements
            ],
            radius_km=radius_km,
            hospital_types=data.hospital_types,
            ownership_types=data.ownership_types,
            department=data.department,
            specialization=data.specialization,
            emergency_services_only=data.emergency_services_only,
            limit=limit,
        ),
        results=[_recommendation(e, config, eta_for(e)) for e in eligible],
        provisional_results=[_recommendation(e, config, eta_for(e)) for e in provisional],
        excluded_hospitals=[
            ExcludedHospital(
                hospital_id=e.hospital.id,
                name=e.hospital.name,
                city=e.hospital.city,
                distance_km=e.hospital.distance_km,
                reason_codes=[x.code for x in e.exclusions],
                reasons=[x.message for x in e.exclusions],
            )
            for e in outcome.excluded[:MAX_EXCLUDED_LISTED]
        ],
        eligible_count=len(outcome.eligible),
        provisional_count=len(outcome.provisional),
        excluded_count=len(outcome.excluded),
        candidates_considered=len(hospitals),
        routing=RoutingInfo(
            provider="osrm" if routing_on else None,
            available=bool(routes) if routing_on else False,
            note="Road-network estimate, no live traffic."
            if routing_on
            else "Routing is not configured.",
        ),
        limitations=limitations,
        nearby_not_on_healthgrid=[
            UnregisteredNearby(
                discovered_id=item.id,
                name=item.name,
                city=item.city,
                address=item.address,
                latitude=item.latitude,
                longitude=item.longitude,
                distance_km=item.distance_km,
                emergency=item.emergency,
                discovery_status=item.discovery_status,
                source=item.sources[0].source,
                external_id=item.sources[0].external_id or "",
                is_simulated=item.is_simulated,
            )
            for item in unregistered
        ],
        discovery=DiscoveryInfo(
            status=provider.status,
            refreshed_at=provider.refreshed_at,
            message=provider.message,
            attribution=provider.attribution,
        ),
    )
    db.add(
        HospitalMatchingRun(
            id=recommendation_id,
            emergency_request_id=request.id,
            patient_id=request.patient_id,
            algorithm_version=ALGORITHM_VERSION,
            config_version=version,
            criteria=result.criteria.model_dump(mode="json"),
            result=result.model_dump(mode="json"),
            eligible_count=result.eligible_count,
            provisional_count=result.provisional_count,
            excluded_count=result.excluded_count,
            generated_at=now,
        )
    )
    # Counts and versions only: no criteria text, no coordinates.
    audit.record(
        db,
        AuditAction.MATCHING_RUN_GENERATED,
        actor=user,
        resource_type="hospital_matching_run",
        resource_id=recommendation_id,
        description=f"Hospital recommendations generated for {request.request_number}.",
        metadata={
            "emergency_request_id": request.id,
            "config_version": version,
            "eligible": result.eligible_count,
            "provisional": result.provisional_count,
            "excluded": result.excluded_count,
            "candidates": result.candidates_considered,
        },
    )
    db.commit()
    logger.info(
        "Matching run id=%s request=%s eligible=%d provisional=%d excluded=%d",
        recommendation_id,
        request.id,
        result.eligible_count,
        result.provisional_count,
        result.excluded_count,
    )
    return result


def _snapshot(db: Session, run: HospitalMatchingRun) -> MatchingResult:
    """A stored run, with the request's *current* status (it may have moved on)."""
    result = MatchingResult.model_validate(run.result)
    request = db.get(EmergencyRequest, run.emergency_request_id)
    if request is not None:
        result.request_status = request.status
        result.selectable = request.status is EmergencyRequestStatus.SUBMITTED
    return result


def get_run(db: Session, user: User, recommendation_id: uuid.UUID) -> MatchingResult:
    patient = get_patient(db, user.id)
    run = db.scalar(
        select(HospitalMatchingRun).where(
            HospitalMatchingRun.id == recommendation_id,
            HospitalMatchingRun.patient_id == patient.id,
        )
    )
    if run is None:
        raise NotFoundError("Recommendation not found.", code="recommendation_not_found")
    return _snapshot(db, run)


def latest_for_request(db: Session, user: User, request_id: uuid.UUID) -> MatchingResult:
    request = _own_request(db, user, request_id)
    run = db.scalar(
        select(HospitalMatchingRun)
        .where(HospitalMatchingRun.emergency_request_id == request.id)
        .order_by(HospitalMatchingRun.generated_at.desc(), HospitalMatchingRun.id)
        .limit(1)
    )
    if run is None:
        raise NotFoundError(
            "No recommendations have been generated for this request yet.",
            code="no_matching_run",
        )
    return _snapshot(db, run)
