import { Clock, Hospital, Info, MapPin, Route } from 'lucide-react'
import { useRef, useState, type ReactNode } from 'react'
import { useAsyncData } from '../../hooks/useAsyncData'
import { usePolling } from '../../hooks/usePolling'
import { useIsLive, useLiveReload, useRealtimeEvents } from '../../hooks/useRealtime'
import { getAssignment, getRoute, getTrail } from '../../services/ambulance.service'
import {
  ASSIGNMENT_EVENTS,
  channels,
  type AmbulanceLocationEventData,
  type EventEnvelope,
} from '../../services/realtime/realtime.types'
import {
  AMBULANCE_TYPE_LABELS,
  ASSIGNMENT_STATUS_LABELS,
  CAPABILITY_LABELS,
  type AssignmentDetail,
  type LastLocation,
} from '../../types/ambulance'
import { formatDateTime } from '../../utils/format'
import { Alert } from '../ui/Alert'
import { Card } from '../ui/Card'
import { ErrorBlock, LoadingBlock } from '../ui/DataStates'
import { formatAge, locationAge } from '../../utils/location'
import { Button } from '../ui/Button'
import { AssignmentStatusBadge, LocationFreshness } from './AmbulanceBadges'
import { DestinationChangeCard } from './DestinationChangeCard'
import { TripMap } from './TripMap'
import { TripProgress } from './TripProgress'
import { useTicker } from './useTicker'

const ROUTE_REFRESH_MS = 30000

function newer(a: LastLocation | null, b: LastLocation | null): LastLocation | null {
  if (!a) return b
  if (!b) return a
  return new Date(b.received_at).getTime() > new Date(a.received_at).getTime() ? b : a
}

function fromEvent(data: AmbulanceLocationEventData, staleAfter: number): LastLocation {
  return {
    latitude: data.latitude,
    longitude: data.longitude,
    accuracy_m: data.accuracy_m,
    heading: data.heading,
    speed_mps: data.speed_mps,
    recorded_at: data.recorded_at,
    received_at: data.server_received_at,
    age_seconds: 0,
    is_stale: staleAfter <= 0,
  }
}

interface TripPanelProps {
  assignmentId: string
  /** Role-specific controls (actions, location sharing). */
  children?: (detail: AssignmentDetail, setDetail: (detail: AssignmentDetail) => void) => ReactNode
  /** Map label for the pickup point (e.g. "You (pickup)" for the patient). */
  pickupLabel?: string
  showTrail?: boolean
}

/**
 * One ambulance trip for any participant. REST is the source of truth: the page
 * reloads on assignment events and after every reconnect; GPS events only move the
 * marker forward (an older fix never replaces a newer one).
 */
export function TripPanel({ assignmentId, children, pickupLabel = 'Pickup', showTrail = false }: TripPanelProps) {
  const detail = useAsyncData(() => getAssignment(assignmentId), [assignmentId])
  const route = useAsyncData(() => getRoute(assignmentId), [assignmentId])
  const trail = useAsyncData(
    () => (showTrail ? getTrail(assignmentId) : Promise.resolve([])),
    [assignmentId, showTrail],
  )
  const [liveFix, setLiveFix] = useState<LastLocation | null>(null)
  const lastRouteAt = useRef(0)
  const now = useTicker(5000)
  const live = useIsLive()

  const reloadAll = () => {
    detail.reload()
    route.reload()
    lastRouteAt.current = Date.now()
  }
  useLiveReload(reloadAll, {
    types: ASSIGNMENT_EVENTS,
    channel: channels.assignment(assignmentId),
    match: (event) => (event.data as { assignment_id?: string }).assignment_id === assignmentId,
  })
  useRealtimeEvents(['ambulance.location_updated'], (event: EventEnvelope) => {
    const data = event.data as unknown as AmbulanceLocationEventData
    if (data.assignment_id !== assignmentId) return
    const staleAfter = detail.data?.gps_stale_after_seconds ?? 60
    setLiveFix((current) => newer(current, fromEvent(data, staleAfter)))
    if (Date.now() - lastRouteAt.current > ROUTE_REFRESH_MS) {
      lastRouteAt.current = Date.now()
      route.reload()
      if (showTrail) trail.reload()
    }
  })
  // Without a live connection, fall back to polling while the trip is active.
  usePolling(reloadAll, 15000, !live && Boolean(detail.data?.is_active))

  if (detail.loading && !detail.data) return <LoadingBlock label="Loading trip…" />
  if (detail.error && !detail.data) return <ErrorBlock error={detail.error} onRetry={detail.reload} />
  if (!detail.data) return null
  const data = detail.data
  const location = data.is_active ? newer(data.last_location, liveFix) : null
  const staleAfter = data.gps_stale_after_seconds
  const isLive = Boolean(location && locationAge(location, now) <= staleAfter)
  const routeData = route.data

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center gap-2">
        <AssignmentStatusBadge status={data.status} />
        <span className="text-sm text-slate-600">
          Ambulance {data.ambulance.ambulance_number} · {AMBULANCE_TYPE_LABELS[data.ambulance.ambulance_type]}
        </span>
      </div>
      <TripProgress status={data.status} />

      {data.status === 'cancelled' && (
        <Alert tone="info" title="This trip was cancelled">
          {data.cancellation_reason ?? 'No reason recorded.'}
        </Alert>
      )}
      {data.status === 'rejected' && (
        <Alert tone="info" title="The crew declined this assignment">
          The hospital can dispatch another ambulance.
          {data.rejection_reason && ` Reason: ${data.rejection_reason}`}
        </Alert>
      )}
      {data.respond_by && (
        <Alert tone="warning">
          Waiting for the crew to accept. The assignment is cancelled automatically if not accepted by{' '}
          {formatDateTime(data.respond_by)}.
        </Alert>
      )}
      {data.is_active && location && !isLive && (
        <Alert tone="warning" title="Location is temporarily unavailable">
          Showing the last reported position ({formatAge(locationAge(location, now))}). It is not live.
        </Alert>
      )}

      {children?.(data, detail.setData)}

      <div className="grid gap-5 lg:grid-cols-[1fr_20rem]">
        <div className="space-y-2">
          <TripMap
            pickup={data.pickup}
            destination={data.destination}
            destinationName={data.hospital.name}
            ambulance={location}
            live={isLive}
            route={routeData?.geometry ?? []}
            trail={trail.data ?? []}
            pickupLabel={pickupLabel}
          />
          <p className="text-xs text-slate-500">
            Map data © OpenStreetMap contributors. Positions come from the crew's device and can be inaccurate.
          </p>
        </div>
        <div className="space-y-4">
          <Card className="space-y-3 p-4">
            <h2 className="flex items-center gap-2 font-semibold text-slate-900">
              <MapPin className="size-4 text-brand-700" aria-hidden="true" />
              Ambulance location
            </h2>
            {data.is_active ? (
              <>
                <LocationFreshness location={location} staleAfterSeconds={staleAfter} />
                {location?.accuracy_m != null && (
                  <p className="text-xs text-slate-600">Accuracy about {Math.round(location.accuracy_m)} m</p>
                )}
                {!data.tracking_allowed && (
                  <p className="text-xs text-slate-600">Tracking starts once the crew accepts the assignment.</p>
                )}
              </>
            ) : (
              <p className="text-sm text-slate-600">Tracking has ended for this trip.</p>
            )}
          </Card>
          <Card className="space-y-3 p-4">
            <h2 className="flex items-center gap-2 font-semibold text-slate-900">
              <Route className="size-4 text-brand-700" aria-hidden="true" />
              Route and estimated time
            </h2>
            {route.error && !routeData ? (
              <div className="space-y-2">
                <p className="text-sm text-slate-600">Route information could not be loaded.</p>
                <Button variant="secondary" onClick={route.reload}>
                  Retry route
                </Button>
              </div>
            ) : !routeData ? (
              <p className="text-sm text-slate-600">Loading route…</p>
            ) : (
              <>
                {routeData.eta_minutes_to_pickup !== null && (
                  <p className="text-sm">
                    <Clock className="mr-1 inline size-4 text-slate-500" aria-hidden="true" />
                    About <strong>{Math.round(routeData.eta_minutes_to_pickup)} min</strong> to the pickup
                  </p>
                )}
                {routeData.eta_minutes_to_hospital !== null && (
                  <p className="text-sm">
                    <Hospital className="mr-1 inline size-4 text-slate-500" aria-hidden="true" />
                    About <strong>{Math.round(routeData.eta_minutes_to_hospital)} min</strong> to the hospital
                  </p>
                )}
                <ul className="space-y-1 text-xs text-slate-600">
                  {routeData.legs.map((leg) => (
                    <li key={`${leg.from_label}-${leg.to_label}`}>
                      {leg.from_label} → {leg.to_label}:{' '}
                      {leg.road_distance_km !== null
                        ? `${leg.road_distance_km} km by road`
                        : `${leg.straight_line_km} km straight line`}
                      {leg.duration_minutes !== null && `, ~${Math.round(leg.duration_minutes)} min`}
                    </li>
                  ))}
                </ul>
                <p className="flex gap-1.5 text-xs text-slate-500">
                  <Info className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
                  {routeData.note}
                </p>
                {data.is_active && !routeData.available && (
                  <div>
                    <Button variant="secondary" loading={route.loading} loadingText="Retrying…" onClick={route.reload}>
                      Retry route
                    </Button>
                  </div>
                )}
              </>
            )}
          </Card>
          {data.can_request_destination_change && (
            <DestinationChangeCard detail={data} onDestinationChanged={reloadAll} />
          )}
          <Card className="space-y-2 p-4 text-sm">
            <h2 className="font-semibold text-slate-900">Trip details</h2>
            <p>
              <span className="text-slate-500">Request:</span> {data.request.request_number}
            </p>
            <p>
              <span className="text-slate-500">Destination:</span> {data.hospital.name}
              {data.hospital.city && `, ${data.hospital.city}`}
            </p>
            {data.pickup.address && (
              <p>
                <span className="text-slate-500">Pickup:</span> {data.pickup.address}
              </p>
            )}
            {data.ambulance.capabilities.length > 0 && (
              <p>
                <span className="text-slate-500">Recorded equipment:</span>{' '}
                {data.ambulance.capabilities.map((c) => CAPABILITY_LABELS[c]).join(', ')}
              </p>
            )}
            <p className="text-xs text-slate-500">
              Equipment is recorded by the hospital and not independently verified.
            </p>
          </Card>
        </div>
      </div>

      <Card className="p-5">
        <h2 className="mb-4 font-semibold text-slate-900">Trip history</h2>
        <ol className="relative space-y-4 border-l border-slate-200 pl-5" aria-label="Trip history">
          {data.history.map((entry, index) => (
            <li key={`${entry.created_at}-${index}`} className="relative">
              <span
                className="absolute -left-[1.6rem] top-1 size-3 rounded-full border-2 border-white bg-brand-600 ring-1 ring-brand-200"
                aria-hidden="true"
              />
              <p className="text-sm font-semibold text-slate-900">{ASSIGNMENT_STATUS_LABELS[entry.new_status]}</p>
              <p className="text-xs text-slate-500">
                {formatDateTime(entry.created_at)} · {entry.actor_label}
              </p>
              {entry.reason && <p className="mt-1 text-sm text-slate-700">{entry.reason}</p>}
            </li>
          ))}
        </ol>
      </Card>
    </div>
  )
}
