import { Crosshair, MapPin, X } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { usePatientLocation, type PatientLocation } from '../../context/patient-location'
import { useGeolocation } from '../../hooks/useGeolocation'
import { TextField } from '../form/TextField'
import { Button } from '../ui/Button'

const SOURCE_LABELS = { device: 'your device location', manual: 'the location you entered', profile: 'your saved location' }

/**
 * Lets the patient choose the search location: device location (asked only when the
 * button is pressed), manual coordinates, or the saved default location. Optional:
 * every page works without it.
 */
export function LocationPicker({ onChange }: { onChange?: (location: PatientLocation | null) => void }) {
  const { location, setLocation } = usePatientLocation()
  const geo = useGeolocation()
  const [manual, setManual] = useState(false)
  const [lat, setLat] = useState('')
  const [lng, setLng] = useState('')
  const [error, setError] = useState<string | null>(null)

  function requestDeviceLocation() {
    geo.request((position) => {
      const next = { ...position, source: 'device' as const }
      setLocation(next)
      onChange?.(next)
    })
  }

  function applyManual(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const latitude = Number(lat)
    const longitude = Number(lng)
    if (lat.trim() === '' || Number.isNaN(latitude) || latitude < -90 || latitude > 90) {
      setError('Latitude must be a number between -90 and 90.')
      return
    }
    if (lng.trim() === '' || Number.isNaN(longitude) || longitude < -180 || longitude > 180) {
      setError('Longitude must be a number between -180 and 180.')
      return
    }
    const next = { latitude, longitude, source: 'manual' as const }
    setError(null)
    setManual(false)
    setLocation(next)
    onChange?.(next)
  }

  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-4 text-sm">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="flex items-center gap-2 text-slate-700">
          <MapPin className="size-4 text-brand-700" aria-hidden="true" />
          {location ? (
            <span>
              Showing distances from {SOURCE_LABELS[location.source]} ({location.latitude.toFixed(3)},{' '}
              {location.longitude.toFixed(3)}).
            </span>
          ) : (
            <span>No location set. Distances are not shown.</span>
          )}
        </p>
        <div className="flex flex-wrap gap-2">
          <Button variant="secondary" onClick={requestDeviceLocation} loading={geo.status === 'requesting'} loadingText="Locating…">
            <Crosshair className="size-4" aria-hidden="true" />
            Use my current location
          </Button>
          <Button variant="secondary" onClick={() => setManual((value) => !value)} aria-expanded={manual}>
            Enter manually
          </Button>
          {location && (
            <Button
              variant="secondary"
              onClick={() => {
                setLocation(null)
                onChange?.(null)
              }}
              aria-label="Clear location"
            >
              <X className="size-4" aria-hidden="true" />
            </Button>
          )}
        </div>
      </div>
      {geo.status === 'denied' && (
        <p role="status" className="mt-2 text-amber-800">
          Location permission was denied. You can enter your location manually; HealthGrid works without it.
        </p>
      )}
      {geo.status === 'unavailable' && (
        <p role="status" className="mt-2 text-amber-800">
          Your location could not be read. Enter it manually instead.
        </p>
      )}
      {manual && (
        <form noValidate onSubmit={applyManual} className="mt-3 grid gap-3 sm:grid-cols-[1fr_1fr_auto] sm:items-end">
          <TextField label="Latitude" inputMode="decimal" value={lat} onChange={(e) => setLat(e.target.value)} placeholder="18.5204" />
          <TextField label="Longitude" inputMode="decimal" value={lng} onChange={(e) => setLng(e.target.value)} placeholder="73.8567" />
          <Button type="submit">Use these coordinates</Button>
          {error && <p className="text-xs font-medium text-red-700 sm:col-span-3">{error}</p>}
        </form>
      )}
      <p className="mt-2 text-xs text-slate-500">
        Your location is used only in this browser session to sort hospitals by distance (rounded to about
        100 m). It is saved only if you store it in your profile.
      </p>
    </div>
  )
}
