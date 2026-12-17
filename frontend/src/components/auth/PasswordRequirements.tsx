import { Check, Circle } from 'lucide-react'
import { passwordRules } from '../../utils/validation'

/** Live checklist of the password policy, updated as the user types. */
export function PasswordRequirements({ password }: { password: string }) {
  return (
    <ul className="mt-2 grid gap-1 sm:grid-cols-2" aria-label="Password requirements">
      {passwordRules(password).map((rule) => (
        <li
          key={rule.id}
          className={`flex items-center gap-1.5 text-xs ${rule.met ? 'text-emerald-700' : 'text-slate-500'}`}
        >
          {rule.met ? (
            <Check className="size-3.5" aria-hidden="true" />
          ) : (
            <Circle className="size-3.5" aria-hidden="true" />
          )}
          <span>
            {rule.label}
            <span className="sr-only">{rule.met ? ' (met)' : ' (not met yet)'}</span>
          </span>
        </li>
      ))}
    </ul>
  )
}
