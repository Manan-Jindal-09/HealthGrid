import { Building2, ClipboardList, LayoutDashboard, Map, Siren, UserRound } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { PatientLocationContext, type PatientLocation } from '../context/patient-location'
import { getMyProfile } from '../services/patients.service'
import { PortalLayout, type PortalNavItem } from './PortalLayout'

const NAV: PortalNavItem[] = [
  { to: '/patient/dashboard', label: 'Dashboard', icon: LayoutDashboard },
  { to: '/patient/emergency/new', label: 'New emergency request', icon: Siren, highlight: true },
  { to: '/patient/requests', label: 'My requests', icon: ClipboardList },
  { to: '/patient/hospitals', label: 'Find hospitals', icon: Building2 },
  { to: '/patient/map', label: 'Nearby hospitals', icon: Map },
  { to: '/patient/profile', label: 'My profile', icon: UserRound },
]

/**
 * Patient Portal shell. Holds the search location for this session in memory: the
 * saved default location from the profile, or one the patient sets on a page.
 */
export default function PatientLayout() {
  const [location, setLocation] = useState<PatientLocation | null>(null)

  useEffect(() => {
    let active = true
    getMyProfile()
      .then((profile) => {
        if (active && profile.default_location) {
          // Only applies if the patient has not chosen a location in the meantime.
          setLocation((current) => current ?? { ...profile.default_location!, source: 'profile' })
        }
      })
      .catch(() => {}) // the pages show their own errors; location stays unset
    return () => {
      active = false
    }
  }, [])

  const value = useMemo(() => ({ location, setLocation }), [location])

  return (
    <PatientLocationContext.Provider value={value}>
      <PortalLayout name="Patient Portal" items={NAV} />
    </PatientLocationContext.Provider>
  )
}
