import 'leaflet/dist/leaflet.css'
import { CircleMarker, MapContainer, Popup, TileLayer, Tooltip } from 'react-leaflet'
import type { HospitalDiscoveryItem } from '../../types/hospital'

interface HospitalMapProps {
  hospitals: HospitalDiscoveryItem[]
  patient: { latitude: number; longitude: number } | null
  selectedId: string | null
  onSelect: (id: string) => void
}

const INDIA_CENTRE: [number, number] = [20.5937, 78.9629]

/**
 * OpenStreetMap tiles via Leaflet. Markers are drawn as circles (no image assets).
 * The list next to the map offers the same information for keyboard and screen-reader users.
 */
export function HospitalMap({ hospitals, patient, selectedId, onSelect }: HospitalMapProps) {
  const centre: [number, number] = patient
    ? [patient.latitude, patient.longitude]
    : hospitals[0]
      ? [hospitals[0].latitude, hospitals[0].longitude]
      : INDIA_CENTRE
  return (
    <MapContainer
      center={centre}
      zoom={patient || hospitals.length ? 11 : 5}
      scrollWheelZoom={false}
      className="h-[28rem] w-full rounded-2xl border border-slate-200"
    >
      <TileLayer
        attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
        url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
      />
      {patient && (
        <CircleMarker
          center={[patient.latitude, patient.longitude]}
          radius={8}
          pathOptions={{ color: '#1d4ed8', fillColor: '#3b82f6', fillOpacity: 0.9 }}
        >
          <Tooltip permanent direction="top">
            You (approximate)
          </Tooltip>
        </CircleMarker>
      )}
      {hospitals.map((hospital) => (
        <CircleMarker
          key={hospital.id}
          center={[hospital.latitude, hospital.longitude]}
          radius={selectedId === hospital.id ? 11 : 8}
          pathOptions={{
            color: selectedId === hospital.id ? '#b91c1c' : '#047857',
            fillColor: selectedId === hospital.id ? '#ef4444' : '#10b981',
            fillOpacity: 0.85,
          }}
          eventHandlers={{ click: () => onSelect(hospital.id) }}
        >
          <Tooltip>{hospital.name}</Tooltip>
          <Popup>
            <strong>{hospital.name}</strong>
            <br />
            {hospital.city}
            {hospital.distance_km !== null && ` · ${hospital.distance_km} km`}
          </Popup>
        </CircleMarker>
      ))}
    </MapContainer>
  )
}
