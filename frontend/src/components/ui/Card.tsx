import type { HTMLAttributes } from 'react'

/** White surface with border and soft shadow; the base of every panel. */
export function Card({ className = '', ...props }: HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={`rounded-2xl border border-slate-200 bg-white shadow-sm ${className}`}
      {...props}
    />
  )
}
