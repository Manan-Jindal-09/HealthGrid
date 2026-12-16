import { Link } from 'react-router'

/** HealthGrid wordmark; links to the overview page. */
export function Logo() {
  return (
    <Link to="/" className="flex items-center gap-2 rounded-lg" aria-label="HealthGrid home">
      <svg viewBox="0 0 32 32" className="size-8" aria-hidden="true">
        <rect width="32" height="32" rx="8" className="fill-brand-700" />
        <path d="M13 7h6v6h6v6h-6v6h-6v-6H7v-6h6z" fill="#fff" />
        <path
          d="M7 16h4l2-3 3 6 2-3h7"
          className="stroke-brand-700"
          strokeWidth="1.6"
          strokeLinecap="round"
          strokeLinejoin="round"
          fill="none"
        />
      </svg>
      <span className="text-lg font-bold tracking-tight text-slate-900">
        Health<span className="text-brand-700">Grid</span>
      </span>
    </Link>
  )
}
