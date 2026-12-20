import { createContext, useContext } from 'react'

export type LocationSource = 'device' | 'manual' | 'profile'

export interface PatientLocation {
  latitude: number
  longitude: number
  source: LocationSource
}

export interface PatientLocationValue {
  location: PatientLocation | null
  setLocation: (location: PatientLocation | null) => void
}

export const PatientLocationContext = createContext<PatientLocationValue>({
  location: null,
  setLocation: () => {},
})

/** The search location chosen in this browser session (memory only, never persisted). */
export function usePatientLocation(): PatientLocationValue {
  return useContext(PatientLocationContext)
}

/** About 100 m precision: enough to sort hospitals, without sending an exact position. */
export function approximate(location: { latitude: number; longitude: number }) {
  return { lat: Number(location.latitude.toFixed(3)), lng: Number(location.longitude.toFixed(3)) }
}
