import 'leaflet/dist/leaflet.css'
import { CircleMarker, MapContainer, Popup, TileLayer, Tooltip } from 'react-leaflet'
import type { Recommendation } from '../../types/matching'

interface RecommendationMapProps {
  origin: { latitude: number; longitude: number }
  recommendations: Recommendation[]
  selectedId: string | null
  onSelect: (id: string) => void
}

/**
 * Request location plus ranked hospitals (OpenStreetMap tiles). Confirmed matches are
 * green with their rank; unconfirmed ones are grey. The card list offers the same data
 * to keyboard and screen-reader users. Only the patient sees this page.
 */
export function RecommendationMap({ origin, recommendations, selectedId, onSelect }: RecommendationMapProps) {
  return (
    <MapContainer
      center={[origin.latitude, origin.longitude]}
      zoom={11}
      scrollWheelZoom={false}
      className="h-80 w-full rounded-2xl border border-slate-200 lg:h-[28rem]"
    >
      <TileLayer
        attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
        url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
      />
      <CircleMarker
        center={[origin.latitude, origin.longitude]}
        radius={8}
        pathOptions={{ color: '#1d4ed8', fillColor: '#3b82f6', fillOpacity: 0.9 }}
      >
        <Tooltip permanent direction="top">
          Request location
        </Tooltip>
      </CircleMarker>
      {recommendations.map((r) => {
        const selected = selectedId === r.hospital.id
        const provisional = r.eligibility_status === 'provisional'
        return (
          <CircleMarker
            key={r.hospital.id}
            center={[r.hospital.latitude, r.hospital.longitude]}
            radius={selected ? 13 : 10}
            pathOptions={{
              color: selected ? '#b91c1c' : provisional ? '#475569' : '#047857',
              fillColor: selected ? '#ef4444' : provisional ? '#94a3b8' : '#10b981',
              fillOpacity: 0.9,
            }}
            eventHandlers={{ click: () => onSelect(r.hospital.id) }}
          >
            <Tooltip permanent direction="center" className="!border-0 !bg-transparent !p-0 !shadow-none">
              <span className="text-xs font-bold text-white">{provisional ? '?' : r.rank}</span>
            </Tooltip>
            <Popup>
              <strong>
                {provisional ? 'Unconfirmed' : `#${r.rank}`} {r.hospital.name}
              </strong>
              <br />
              Score {r.overall_score.toFixed(1)}
              {r.distance.distance_km !== null && ` · ${r.distance.distance_km} km`}
              {r.eta && ` · ~${Math.round(r.eta.duration_minutes)} min`}
            </Popup>
          </CircleMarker>
        )
      })}
    </MapContainer>
  )
}
