import type { LastLocation } from '../types/ambulance'

export function formatAge(seconds: number): string {
  if (seconds < 60) return `${seconds} s ago`
  if (seconds < 3600) return `${Math.floor(seconds / 60)} min ago`
  return `${Math.floor(seconds / 3600)} h ago`
}

/** Age of a location, counted on from the server's receive time (``received_at``). */
export function locationAge(location: LastLocation, now: number): number {
  return Math.max(0, Math.round((now - new Date(location.received_at).getTime()) / 1000))
}
