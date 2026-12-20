/** Client-side checks mirroring the backend quantity rules (the server re-validates). */
export interface QuantityValues {
  total_quantity: string
  occupied_quantity: string
  reserved_quantity: string
  out_of_service_quantity: string
}

export type QuantityField = keyof QuantityValues

export const MAX_QUANTITY = 100_000

export function parseQuantity(value: string): number | null {
  if (!/^\d+$/.test(value.trim())) return null
  const number = Number(value)
  return number <= MAX_QUANTITY ? number : null
}

export interface QuantityCheck {
  errors: Partial<Record<QuantityField, string>>
  /** Available after the change, or null while the numbers are invalid. */
  available: number | null
  allocationError: string | null
}

export function checkQuantities(values: QuantityValues): QuantityCheck {
  const errors: Partial<Record<QuantityField, string>> = {}
  const parsed = {} as Record<QuantityField, number>
  for (const field of Object.keys(values) as QuantityField[]) {
    const value = values[field].trim() === '' && field !== 'total_quantity' ? '0' : values[field]
    const number = parseQuantity(value)
    if (number === null) errors[field] = `Enter a whole number from 0 to ${MAX_QUANTITY.toLocaleString('en-IN')}.`
    else parsed[field] = number
  }
  if (Object.keys(errors).length > 0) return { errors, available: null, allocationError: null }
  const allocated = parsed.occupied_quantity + parsed.reserved_quantity + parsed.out_of_service_quantity
  const available = parsed.total_quantity - allocated
  return {
    errors,
    available: available >= 0 ? available : null,
    allocationError:
      available < 0 ? 'Occupied, reserved and out-of-service together cannot exceed the total.' : null,
  }
}

export function quantitiesPayload(values: QuantityValues) {
  const number = (value: string) => (value.trim() === '' ? 0 : Number(value))
  return {
    total_quantity: number(values.total_quantity),
    occupied_quantity: number(values.occupied_quantity),
    reserved_quantity: number(values.reserved_quantity),
    out_of_service_quantity: number(values.out_of_service_quantity),
  }
}
