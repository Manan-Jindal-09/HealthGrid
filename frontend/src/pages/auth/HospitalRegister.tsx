import { ArrowLeft } from 'lucide-react'
import { Link } from 'react-router'
import { Alert } from '../../components/ui/Alert'
import { StageBadge } from '../../components/ui/StageBadge'

const STEPS = [
  {
    title: 'Submit hospital details',
    text: 'Name, government or private type, address and map location, contact details and emergency services, together with the authorized administrator’s account.',
  },
  {
    title: 'Verification review',
    text: 'HealthGrid verification staff review the registration. Until approved it is shown as “pending verification” and cannot publish resources.',
  },
  {
    title: 'Administrator activation',
    text: 'On approval the administrator account is activated and linked to that one hospital. It can never manage another hospital.',
  },
  {
    title: 'Manage your hospital',
    text: 'Add departments and specialists and keep beds, ICU, ventilators and oxygen up to date, with freshness and verification labels shown to patients.',
  },
]

/**
 * Hospital onboarding needs the hospitals table and the verification workflow,
 * which Stage 3 builds. Until then this page explains the process honestly
 * instead of showing a form that cannot work.
 */
export default function HospitalRegisterPage() {
  return (
    <div>
      <Link
        to="/login"
        className="inline-flex items-center gap-1.5 text-sm font-medium text-slate-600 hover:text-brand-700"
      >
        <ArrowLeft className="size-4" aria-hidden="true" />
        Back to sign in
      </Link>

      <div className="mt-4 flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-bold tracking-tight text-slate-900">Register your hospital</h1>
        <StageBadge stage={3} />
      </div>
      <p className="mt-2 text-sm text-slate-600">
        Hospitals join HealthGrid through a verified onboarding process, so patients can trust the
        information they see.
      </p>

      <Alert tone="info" title="Hospital onboarding opens in Stage 3" className="mt-6">
        Hospital profiles and the verification workflow are built in the next development stage.
        Until then no hospital accounts can be created, and HealthGrid never creates placeholder
        hospitals.
      </Alert>

      <ol className="mt-6 space-y-4">
        {STEPS.map((step, index) => (
          <li key={step.title} className="flex gap-3">
            <span className="flex size-7 shrink-0 items-center justify-center rounded-full bg-brand-50 text-sm font-semibold text-brand-700">
              {index + 1}
            </span>
            <div>
              <p className="text-sm font-semibold text-slate-900">{step.title}</p>
              <p className="mt-0.5 text-sm text-slate-600">{step.text}</p>
            </div>
          </li>
        ))}
      </ol>

      <p className="mt-6 text-xs text-slate-500">
        A registration always creates a new hospital record. It can never take over an existing
        hospital.
      </p>
    </div>
  )
}
