import { useCallback, useState, type ChangeEvent } from 'react'

export type FieldErrors<Field extends string> = Partial<Record<Field, string>>

/**
 * Per-field validation messages for a form. A field's message disappears as
 * soon as the user edits that field, so corrected fields never show stale errors.
 */
export function useFieldErrors<Field extends string>() {
  const [errors, setErrors] = useState<FieldErrors<Field>>({})

  const clearError = useCallback((field: Field) => {
    setErrors((current) => {
      if (current[field] === undefined) return current
      const next = { ...current }
      delete next[field]
      return next
    })
  }, [])

  /** onChange for a text input: stores the value and clears that field's error. */
  const handleText = useCallback(
    (field: Field, setValue: (value: string) => void) =>
      (event: ChangeEvent<HTMLInputElement>) => {
        setValue(event.target.value)
        clearError(field)
      },
    [clearError],
  )

  /** onChange for a checkbox: stores the checked state and clears that field's error. */
  const handleCheck = useCallback(
    (field: Field, setChecked: (checked: boolean) => void) =>
      (event: ChangeEvent<HTMLInputElement>) => {
        setChecked(event.target.checked)
        clearError(field)
      },
    [clearError],
  )

  return { errors, setErrors, clearError, handleText, handleCheck }
}
