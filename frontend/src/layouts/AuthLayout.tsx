import { Building2, KeyRound, ShieldCheck } from 'lucide-react'
import type { ReactNode } from 'react'
import { Outlet } from 'react-router'
import { Logo } from '../components/Logo'

const POINTS: { icon: ReactNode; title: string; text: string }[] = [
  {
    icon: <ShieldCheck className="size-5" aria-hidden="true" />,
    title: 'Role-based access',
    text: 'Patients, hospital administrators, ambulance operators and verification staff each see only what their role allows.',
  },
  {
    icon: <KeyRound className="size-5" aria-hidden="true" />,
    title: 'Protected sessions',
    text: 'Short-lived access tokens, rotating refresh tokens and sign-out on every device after a password change.',
  },
  {
    icon: <Building2 className="size-5" aria-hidden="true" />,
    title: 'Verified hospitals',
    text: 'Hospitals join through a reviewed onboarding process; privileged accounts are never self-registered.',
  },
]

/** Two-column shell for sign-in, sign-up and password pages. */
export default function AuthLayout() {
  return (
    <div className="flex min-h-screen bg-slate-50">
      <aside className="hidden w-[42%] max-w-xl flex-col justify-between bg-brand-900 p-10 text-white lg:flex">
        <Logo inverted />
        <div>
          <h2 className="text-3xl font-bold leading-tight tracking-tight">
            One secure entry point for emergency coordination.
          </h2>
          <ul className="mt-8 space-y-6">
            {POINTS.map((point) => (
              <li key={point.title} className="flex gap-4">
                <span className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-white/10 text-brand-100">
                  {point.icon}
                </span>
                <div>
                  <p className="font-semibold">{point.title}</p>
                  <p className="mt-1 text-sm leading-relaxed text-brand-100">{point.text}</p>
                </div>
              </li>
            ))}
          </ul>
        </div>
        <p className="text-xs leading-relaxed text-brand-200">
          Development build with synthetic data. Not a medical device. In an emergency, call your
          local emergency number.
        </p>
      </aside>

      <main id="main-content" className="flex flex-1 flex-col px-4 py-8 sm:px-8">
        <div className="lg:hidden">
          <Logo />
        </div>
        <div className="flex flex-1 items-center justify-center py-10">
          <div className="w-full max-w-md">
            <Outlet />
          </div>
        </div>
      </main>
    </div>
  )
}
