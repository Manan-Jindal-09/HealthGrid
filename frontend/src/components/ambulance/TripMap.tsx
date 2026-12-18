import 'leaflet/dist/leaflet.css'
import { CircleMarker, MapContainer, Polyline, TileLayer, Tooltip } from 'react-leaflet'
import type { GeoPoint, LastLocation } from '../../types/ambulance'

interface TripMapProps {
  pickup: GeoPoint
  destination: GeoPoint
  destinationName: string
  ambulance: LastLocation | null
  /** Whether ``ambulance`` is a current fix (else drawn grey as "last known"). */
  live: boolean
  route: [number, number][]
  trail?: GeoPoint[]
  pickupLabel?: string
}

/**
 * OpenStreetMap + Leaflet. Circles only (no image assets). The details beside the map
 * carry the same information in text for keyboard and screen-reader users.
 */
export function TripMap({
  pickup,
  destination,
  destinationName,
  ambulance,
  live,
  route,
  trail = [],
  pickupLabel = 'Pickup',
}: TripMapProps) {
  const centre: [number, number] = ambulance
    ? [ambulance.latitude, ambulance.longitude]
    : [(pickup.latitude + destination.latitude) / 2, (pickup.longitude + destination.longitude) / 2]
  return (
    <MapContainer center={centre} zoom={13} scrollWheelZoom={false} className="h-80 w-full rounded-2xl border border-slate-200 sm:h-96">
      <TileLayer
        attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
        url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
      />
      {route.length > 1 && <Polyline positions={route} pathOptions={{ color: '#1d4ed8', weight: 4, opacity: 0.7 }} />}
      {trail.length > 1 && (
        <Polyline
          positions={trail.map((p) => [p.latitude, p.longitude] as [number, number])}
          pathOptions={{ color: '#64748b', weight: 3, dashArray: '4 6' }}
        />
      )}
      <CircleMarker center={[pickup.latitude, pickup.longitude]} radius={8} pathOptions={{ color: '#b45309', fillColor: '#f59e0b', fillOpacity: 0.9 }}>
        <Tooltip>{pickupLabel}</Tooltip>
      </CircleMarker>
      <CircleMarker
        center={[destination.latitude, destination.longitude]}
        radius={9}
        pathOptions={{ color: '#047857', fillColor: '#10b981', fillOpacity: 0.9 }}
      >
        <Tooltip>{destinationName}</Tooltip>
      </CircleMarker>
      {ambulance && (
        <CircleMarker
          center={[ambulance.latitude, ambulance.longitude]}
          radius={10}
          pathOptions={
            live
              ? { color: '#b91c1c', fillColor: '#ef4444', fillOpacity: 0.95 }
              : { color: '#475569', fillColor: '#94a3b8', fillOpacity: 0.8 }
          }
        >
          <Tooltip permanent direction="top">
            {live ? 'Ambulance' : 'Ambulance (last known)'}
          </Tooltip>
        </CircleMarker>
      )}
    </MapContainer>
  )
}
