import type {
  Ambulance,
  AmbulanceCapability,
  AmbulanceCreate,
  AmbulanceType,
  AssignmentAction,
  AssignmentDetail,
  AssignmentSummary,
  DestinationChange,
  DestinationOption,
  EligibleAmbulances,
  FleetOperator,
  GeoPoint,
  LocationResult,
  LocationUpdate,
  OperatorProfile,
  PatientAmbulanceStatus,
  RouteInfo,
} from '../types/ambulance'
import { apiClient } from './api'
import { cleanParams, unwrap } from './request'

// ----- Hospital: fleet -----

export function listFleet(): Promise<Ambulance[]> {
  return unwrap(apiClient.get<Ambulance[]>('/hospitals/me/ambulances'))
}

export function createAmbulance(payload: AmbulanceCreate): Promise<Ambulance> {
  return unwrap(apiClient.post<Ambulance>('/hospitals/me/ambulances', payload))
}

export function updateAmbulance(id: string, payload: Partial<AmbulanceCreate>): Promise<Ambulance> {
  return unwrap(apiClient.patch<Ambulance>(`/hospitals/me/ambulances/${id}`, payload))
}

export function setCrew(id: string, operatorId: string | null): Promise<Ambulance> {
  return unwrap(apiClient.post<Ambulance>(`/hospitals/me/ambulances/${id}/crew`, { operator_id: operatorId }))
}

export function setOutOfService(id: string, outOfService: boolean): Promise<Ambulance> {
  return unwrap(
    apiClient.post<Ambulance>(`/hospitals/me/ambulances/${id}/service-status`, { out_of_service: outOfService }),
  )
}

export function setAmbulanceActive(id: string, active: boolean): Promise<Ambulance> {
  return unwrap(apiClient.post<Ambulance>(`/hospitals/me/ambulances/${id}/${active ? 'reactivate' : 'deactivate'}`))
}

export function listFleetOperators(): Promise<FleetOperator[]> {
  return unwrap(apiClient.get<FleetOperator[]>('/hospitals/me/ambulance-operators'))
}

export function suspendOperator(id: string, reason: string): Promise<FleetOperator[]> {
  return unwrap(apiClient.post<FleetOperator[]>(`/hospitals/me/ambulance-operators/${id}/suspend`, { reason }))
}

export function reinstateOperator(id: string): Promise<FleetOperator[]> {
  return unwrap(apiClient.post<FleetOperator[]>(`/hospitals/me/ambulance-operators/${id}/reinstate`))
}

// ----- Hospital: dispatch -----

export function getEligibleAmbulances(
  requestId: string,
  filters: { ambulance_type?: AmbulanceType; capability?: AmbulanceCapability[] } = {},
): Promise<EligibleAmbulances> {
  // Repeated ?capability=a&capability=b, as FastAPI expects for list query parameters.
  const params = new URLSearchParams()
  if (filters.ambulance_type) params.set('ambulance_type', filters.ambulance_type)
  for (const capability of filters.capability ?? []) params.append('capability', capability)
  return unwrap(
    apiClient.get<EligibleAmbulances>(`/hospitals/me/requests/${requestId}/eligible-ambulances`, { params }),
  )
}

export function dispatchAmbulance(
  requestId: string,
  payload: { ambulance_id: string; required_capabilities: AmbulanceCapability[]; note?: string },
): Promise<AssignmentDetail> {
  return unwrap(apiClient.post<AssignmentDetail>(`/hospitals/me/requests/${requestId}/ambulance-assignments`, payload))
}

export function listHospitalTrips(active?: boolean): Promise<AssignmentSummary[]> {
  return unwrap(
    apiClient.get<AssignmentSummary[]>('/hospitals/me/ambulance-assignments', { params: cleanParams({ active }) }),
  )
}

// ----- Operator -----

export function getOperatorProfile(): Promise<OperatorProfile> {
  return unwrap(apiClient.get<OperatorProfile>('/operators/me'))
}

export function updateOperatorProfile(payload: { phone?: string | null; license_number?: string | null }) {
  return unwrap(apiClient.patch<OperatorProfile>('/operators/me', payload))
}

export function setDuty(onDuty: boolean): Promise<OperatorProfile> {
  return unwrap(apiClient.post<OperatorProfile>('/operators/me/duty', { on_duty: onDuty }))
}

export function listOperatorAssignments(): Promise<AssignmentSummary[]> {
  return unwrap(apiClient.get<AssignmentSummary[]>('/operators/me/assignments'))
}

export function sendLocation(assignmentId: string, payload: LocationUpdate): Promise<LocationResult> {
  return unwrap(apiClient.post<LocationResult>(`/ambulance-assignments/${assignmentId}/location`, payload))
}

// ----- Patient -----

export function getRequestAmbulance(requestId: string): Promise<PatientAmbulanceStatus> {
  return unwrap(apiClient.get<PatientAmbulanceStatus>(`/emergency-requests/${requestId}/ambulance`))
}

export function requestAmbulance(requestId: string): Promise<PatientAmbulanceStatus> {
  return unwrap(apiClient.post<PatientAmbulanceStatus>(`/emergency-requests/${requestId}/ambulance`))
}

// ----- Every participant of a trip -----

export function getAssignment(id: string): Promise<AssignmentDetail> {
  return unwrap(apiClient.get<AssignmentDetail>(`/ambulance-assignments/${id}`))
}

export function assignmentAction(id: string, action: AssignmentAction, reason?: string): Promise<AssignmentDetail> {
  return unwrap(apiClient.post<AssignmentDetail>(`/ambulance-assignments/${id}/${action}`, reason ? { reason } : {}))
}

export function getRoute(id: string): Promise<RouteInfo> {
  return unwrap(apiClient.get<RouteInfo>(`/ambulance-assignments/${id}/route`))
}

export function getTrail(id: string): Promise<GeoPoint[]> {
  return unwrap(apiClient.get<GeoPoint[]>(`/ambulance-assignments/${id}/trail`))
}

// ----- Destination changes (Stage 9) -----

export function getDestinationOptions(assignmentId: string, query?: string): Promise<DestinationOption[]> {
  return unwrap(
    apiClient.get<DestinationOption[]>(`/ambulance-assignments/${assignmentId}/destination-options`, {
      params: cleanParams({ q: query }),
    }),
  )
}

export function listDestinationChanges(assignmentId: string): Promise<DestinationChange[]> {
  return unwrap(apiClient.get<DestinationChange[]>(`/ambulance-assignments/${assignmentId}/destination-change-requests`))
}

export function requestDestinationChange(
  assignmentId: string,
  payload: { proposed_hospital_id: string; reason: string },
): Promise<DestinationChange> {
  return unwrap(
    apiClient.post<DestinationChange>(`/ambulance-assignments/${assignmentId}/destination-change-requests`, payload),
  )
}

export function listHospitalDestinationChanges(pendingOnly = false): Promise<DestinationChange[]> {
  return unwrap(
    apiClient.get<DestinationChange[]>('/hospitals/me/destination-change-requests', {
      params: cleanParams({ pending: pendingOnly || undefined }),
    }),
  )
}

export function approveDestinationChange(id: string, reason?: string): Promise<DestinationChange> {
  return unwrap(apiClient.post<DestinationChange>(`/destination-change-requests/${id}/approve`, { reason }))
}

export function rejectDestinationChange(id: string, reason: string): Promise<DestinationChange> {
  return unwrap(apiClient.post<DestinationChange>(`/destination-change-requests/${id}/reject`, { reason }))
}

export function cancelDestinationChange(id: string): Promise<DestinationChange> {
  return unwrap(apiClient.post<DestinationChange>(`/destination-change-requests/${id}/cancel`, {}))
}
