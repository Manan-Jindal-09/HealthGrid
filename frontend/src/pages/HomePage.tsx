import {
  Ambulance,
  ArrowRight,
  BedDouble,
  Building2,
  MapPin,
  Radio,
  Route,
  ShieldCheck,
  Stethoscope,
  UserRound,
} from 'lucide-react'
import type { ReactNode } from 'react'
import { Link } from 'react-router'
import { SystemStatusCard } from '../components/SystemStatusCard'
import { Card } from '../components/ui/Card'
import { StageBadge } from '../components/ui/StageBadge'
import { useAuth } from '../hooks/useAuth'
import { ROLE_HOME, ROLE_PORTAL_NAME } from '../types/auth'

interface PortalSummary {
  to: string
  title: string
  audience: string
  description: string
  icon: ReactNode
  stage: number
}

const PORTALS: PortalSummary[] = [
  {
    to: '/patient',
    title: 'Patient Portal',
    audience: 'Patients and families',
    description:
      'Share your location, submit an emergency request, compare suitable hospitals and track an assigned ambulance.',
    icon: <UserRound className="size-5" aria-hidden="true" />,
    stage: 4,
  },
  {
    to: '/hospital',
    title: 'Hospital Portal',
    audience: 'Government and private hospitals',
    description:
      'Maintain departments, specialists, beds, ICU, ventilators and oxygen, and respond to incoming emergency requests.',
    icon: <Building2 className="size-5" aria-hidden="true" />,
    stage: 3,
  },
  {
    to: '/operator',
    title: 'Ambulance Operator',
    audience: 'Ambulance crews (mobile view)',
    description:
      'Receive assignments, stream GPS location, follow the route and report pickup and arrival.',
    icon: <Ambulance className="size-5" aria-hidden="true" />,
    stage: 7,
  },
]

const CAPABILITIES: { icon: ReactNode; title: string; text: string; stage: number }[] = [
  {
    icon: <BedDouble className="size-5" aria-hidden="true" />,
    title: 'Resource intelligence',
    text: 'Beds, ICU, ventilators and oxygen with freshness and verification labels.',
    stage: 3,
  },
  {
    icon: <Stethoscope className="size-5" aria-hidden="true" />,
    title: 'Hospital matching',
    text: 'Hard requirement filtering, explainable scoring and ranked recommendations.',
    stage: 6,
  },
  {
    icon: <MapPin className="size-5" aria-hidden="true" />,
    title: 'Geospatial discovery',
    text: 'PostGIS proximity search over hospitals, shown on an OpenStreetMap map.',
    stage: 4,
  },
  {
    icon: <Radio className="size-5" aria-hidden="true" />,
    title: 'Real-time sync',
    text: 'WebSocket updates keep both portals current without manual refresh.',
    stage: 5,
  },
  {
    icon: <Route className="size-5" aria-hidden="true" />,
    title: 'Routing & ETA',
    text: 'Road routes and travel times when an OSRM server is configured; straight-line distance (no ETA) otherwise.',
    stage: 7,
  },
  {
    icon: <ShieldCheck className="size-5" aria-hidden="true" />,
    title: 'Secure access',
    text: 'JWT access tokens, rotating HttpOnly refresh cookies and role-based permissions.',
    stage: 2,
  },
]

export default function HomePage() {
  const { user } = useAuth()
  return (
    <div className="space-y-16">
      <section className="grid items-start gap-10 lg:grid-cols-[1.25fr_1fr]">
        <div>
          <p className="inline-flex items-center rounded-full bg-brand-50 px-3 py-1 text-xs font-semibold text-brand-700 ring-1 ring-brand-600/15 ring-inset">
            Unified Healthcare Resource Intelligence &amp; Emergency Coordination
          </p>
          <h1 className="mt-5 text-4xl font-bold tracking-tight text-slate-900 sm:text-5xl">
            Find the right hospital, <span className="text-brand-700">faster</span>.
          </h1>
          <p className="mt-5 max-w-xl text-lg leading-relaxed text-slate-600">
            HealthGrid connects patients, government and private hospitals and ambulance crews
            through one platform, with up-to-date resource availability, location-aware hospital
            recommendations and live ambulance coordination.
          </p>
          <div className="mt-8 flex flex-wrap gap-3">
            {user ? (
              <Link
                to={ROLE_HOME[user.role]}
                className="inline-flex items-center gap-2 rounded-xl bg-brand-700 px-5 py-3 text-sm font-semibold text-white shadow-sm hover:bg-brand-800"
              >
                Go to {ROLE_PORTAL_NAME[user.role]}
                <ArrowRight className="size-4" aria-hidden="true" />
              </Link>
            ) : (
              <>
                <Link
                  to="/register"
                  className="inline-flex items-center gap-2 rounded-xl bg-brand-700 px-5 py-3 text-sm font-semibold text-white shadow-sm hover:bg-brand-800"
                >
                  Create patient account
                  <ArrowRight className="size-4" aria-hidden="true" />
                </Link>
                <Link
                  to="/login"
                  className="inline-flex items-center gap-2 rounded-xl border border-slate-300 bg-white px-5 py-3 text-sm font-semibold text-slate-800 hover:bg-slate-50"
                >
                  Sign in
                </Link>
              </>
            )}
          </div>
        </div>

        <SystemStatusCard />
      </section>

      <section aria-labelledby="portals-title">
        <h2 id="portals-title" className="text-2xl font-bold tracking-tight text-slate-900">
          Two portals, one coordinated platform
        </h2>
        <p className="mt-2 text-slate-600">
          One shared backend and database. Ambulance operators use a dedicated, role-protected
          view inside the same application.
        </p>
        <div className="mt-6 grid gap-5 md:grid-cols-3">
          {PORTALS.map((portal) => (
            <Link key={portal.to} to={portal.to} className="group rounded-2xl">
              <Card className="flex h-full flex-col p-6 transition group-hover:border-brand-200 group-hover:shadow-md">
                <div className="flex items-center justify-between">
                  <span className="flex size-10 items-center justify-center rounded-xl bg-brand-50 text-brand-700">
                    {portal.icon}
                  </span>
                  <StageBadge stage={portal.stage} />
                </div>
                <h3 className="mt-4 text-lg font-semibold text-slate-900">{portal.title}</h3>
                <p className="text-xs font-medium text-slate-500">{portal.audience}</p>
                <p className="mt-3 flex-1 text-sm leading-relaxed text-slate-600">
                  {portal.description}
                </p>
                <span className="mt-4 inline-flex items-center gap-1 text-sm font-semibold text-brand-700">
                  View plan
                  <ArrowRight
                    className="size-4 transition group-hover:translate-x-0.5"
                    aria-hidden="true"
                  />
                </span>
              </Card>
            </Link>
          ))}
        </div>
      </section>

      <section aria-labelledby="capabilities-title">
        <h2 id="capabilities-title" className="text-2xl font-bold tracking-tight text-slate-900">
          Platform capabilities
        </h2>
        <p className="mt-2 text-slate-600">
          Delivered stage by stage. Each capability shows the stage that builds it.
        </p>
        <ul className="mt-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {CAPABILITIES.map((capability) => (
            <li key={capability.title}>
              <Card className="h-full p-5">
                <div className="flex items-center justify-between">
                  <span className="text-brand-700">{capability.icon}</span>
                  <StageBadge stage={capability.stage} />
                </div>
                <h3 className="mt-3 font-semibold text-slate-900">{capability.title}</h3>
                <p className="mt-1 text-sm text-slate-600">{capability.text}</p>
              </Card>
            </li>
          ))}
        </ul>
      </section>
    </div>
  )
}
