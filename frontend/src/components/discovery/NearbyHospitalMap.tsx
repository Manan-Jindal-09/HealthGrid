import 'leaflet/dist/leaflet.css'
import { useEffect } from 'react'
import { Circle, CircleMarker, MapContainer, Popup, TileLayer, Tooltip, useMap, useMapEvents } from 'react-leaflet'
import type { DiscoveryStatus, NearbyHospital } from '../../types/discovery'
import { DISCOVERY_STATUS_LABELS, hospitalDisplayName } from '../../types/discovery'
import { MAP_ATTRIBUTION, MAP_TILE_URL } from '../../utils/map'

/**
 * Marker styles differ in outline, fill AND line style, and the legend below the map spells
 * each one out, so the status never depends on colour alone.
 */
const MARKER_STYLES: Record<DiscoveryStatus, { color: string; fillColor: string; fillOpacity: number; dashArray?: string; radius: number }> = {
  verified_partner: { color: '#065f46', fillColor: '#10b981', fillOpacity: 0.9, radius: 10 },
  registered_pending_verification: { color: '#92400e', fillColor: '#fbbf24', fillOpacity: 0.85, dashArray: '2 3', radius: 8 },
  discovered_unverified: { color: '#1d4ed8', fillColor: '#ffffff', fillOpacity: 0.9, radius: 7 },
  disputed: { color: '#991b1b', fillColor: '#fecaca', fillOpacity: 0.8, dashArray: '4 3', radius: 7 },
}

const LEGEND: { status: DiscoveryStatus; shape: string }[] = [
  { status: 'verified_partner', shape: 'large solid green circle' },
  { status: 'registered_pending_verification', shape: 'amber circle, dotted outline' },
  { status: 'discovered_unverified', shape: 'small white circle, blue outline' },
  { status: 'disputed', shape: 'pink circle, dashed red outline' },
]

const INDIA_CENTRE: [number, number] = [20.5937, 78.9629]

function Recentre({ centre, zoom }: { centre: [number, number]; zoom: number }) {
  const map = useMap()
  useEffect(() => {
    map.setView(centre, zoom)
  }, [map, centre[0], centre[1], zoom]) // eslint-disable-line react-hooks/exhaustive-deps
  return null
}

function ClickToPick({ onPick }: { onPick?: (latitude: number, longitude: number) => void }) {
  useMapEvents({
    click: (event) => onPick?.(event.latlng.lat, event.latlng.lng),
  })
  return null
}

const ZOOM_FOR_RADIUS: Record<number, number> = { 5: 13, 10: 12, 25: 10, 50: 9 }

interface Props {
  hospitals: NearbyHospital[]
  origin: { latitude: number; longitude: number } | null
  radiusKm: number
  selectedId: string | null
  onSelect: (id: string) => void
  onPick?: (latitude: number, longitude: number) => void
}

export function NearbyHospitalMap({ hospitals, origin, radiusKm, selectedId, onSelect, onPick }: Props) {
  const centre: [number, number] = origin ? [origin.latitude, origin.longitude] : INDIA_CENTRE
  const zoom = origin ? (ZOOM_FOR_RADIUS[radiusKm] ?? 10) : 5
  return (
    <div className="space-y-2">
      <MapContainer
        center={centre}
        zoom={zoom}
        scrollWheelZoom={false}
        className="h-[28rem] w-full rounded-2xl border border-slate-200"
      >
        <TileLayer attribution={MAP_ATTRIBUTION} url={MAP_TILE_URL} />
        <Recentre centre={centre} zoom={zoom} />
        <ClickToPick onPick={onPick} />
        {origin && (
          <>
            <Circle
              center={[origin.latitude, origin.longitude]}
              radius={radiusKm * 1000}
              pathOptions={{ color: '#64748b', weight: 1, fillOpacity: 0.04 }}
            />
            <CircleMarker
              center={[origin.latitude, origin.longitude]}
              radius={7}
              pathOptions={{ color: '#7c3aed', fillColor: '#8b5cf6', fillOpacity: 1 }}
            >
              <Tooltip permanent direction="top">
                Search point (approximate)
              </Tooltip>
            </CircleMarker>
          </>
        )}
        {hospitals.map((hospital) => {
          const style = MARKER_STYLES[hospital.discovery_status]
          const selected = hospital.id === selectedId
          return (
            <CircleMarker
              key={hospital.id}
              center={[hospital.latitude, hospital.longitude]}
              radius={selected ? style.radius + 4 : style.radius}
              pathOptions={{ ...style, weight: selected ? 4 : 2 }}
              eventHandlers={{ click: () => onSelect(hospital.id) }}
            >
              <Tooltip>{hospitalDisplayName(hospital)}</Tooltip>
              <Popup>
                <strong>{hospitalDisplayName(hospital)}</strong>
                <br />
                {DISCOVERY_STATUS_LABELS[hospital.discovery_status]}
                {hospital.distance_km !== null && ` · ${hospital.distance_km} km`}
              </Popup>
            </CircleMarker>
          )
        })}
      </MapContainer>
      <ul aria-label="Map legend" className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-slate-600">
        {LEGEND.map(({ status, shape }) => {
          const style = MARKER_STYLES[status]
          return (
            <li key={status} className="flex items-center gap-1.5">
              <svg width="14" height="14" aria-hidden="true">
                <circle
                  cx="7"
                  cy="7"
                  r="5"
                  fill={style.fillColor}
                  stroke={style.color}
                  strokeWidth="2"
                  strokeDasharray={style.dashArray}
                />
              </svg>
              {DISCOVERY_STATUS_LABELS[status]} <span className="sr-only">({shape})</span>
            </li>
          )
        })}
        {onPick && <li>Click the map to search from that point.</li>}
      </ul>
    </div>
  )
}
