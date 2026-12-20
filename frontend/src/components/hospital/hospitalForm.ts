import type {
  HospitalDetailsInput,
  HospitalPrivate,
  HospitalType,
  OwnershipType,
} from '../../types/hospital'
import { isValidEmail, isValidPhone } from '../../utils/validation'

/** Form state: every input is a string (or boolean) until it is submitted. */
export interface HospitalFormValues {
  name: string
  registration_number: string
  hospital_type: HospitalType | ''
  ownership_type: OwnershipType | ''
  description: string
  email: string
  phone: string
  emergency_phone: string
  website: string
  address_line: string
  city: string
  state: string
  postal_code: string
  country: string
  latitude: string
  longitude: string
  open_24_hours: boolean
  operating_hours: string
  emergency_services_available: boolean
}

export type HospitalField = keyof HospitalFormValues

export const EMPTY_HOSPITAL_FORM: HospitalFormValues = {
  name: '',
  registration_number: '',
  hospital_type: '',
  ownership_type: '',
  description: '',
  email: '',
  phone: '',
  emergency_phone: '',
  website: '',
  address_line: '',
  city: '',
  state: '',
  postal_code: '',
  country: 'India',
  latitude: '',
  longitude: '',
  open_24_hours: true,
  operating_hours: '',
  emergency_services_available: false,
}

export function formFromHospital(hospital: HospitalPrivate): HospitalFormValues {
  return {
    name: hospital.name,
    registration_number: hospital.registration_number,
    hospital_type: hospital.hospital_type,
    ownership_type: hospital.ownership_type,
    description: hospital.description ?? '',
    email: hospital.email,
    phone: hospital.phone,
    emergency_phone: hospital.emergency_phone ?? '',
    website: hospital.website ?? '',
    address_line: hospital.address_line,
    city: hospital.city,
    state: hospital.state,
    postal_code: hospital.postal_code,
    country: hospital.country,
    latitude: String(hospital.latitude),
    longitude: String(hospital.longitude),
    open_24_hours: hospital.open_24_hours,
    operating_hours: hospital.operating_hours ?? '',
    emergency_services_available: hospital.emergency_services_available,
  }
}

const REGISTRATION_NUMBER = /^[A-Za-z0-9][A-Za-z0-9/.\- ]{2,63}$/

/** Mirrors the backend validation (backend/app/modules/hospitals/schemas.py). */
export function validateHospitalForm(values: HospitalFormValues): Partial<Record<HospitalField, string>> {
  const errors: Partial<Record<HospitalField, string>> = {}
  const name = values.name.trim()
  if (name.length < 3) errors.name = 'Enter the hospital name (at least 3 characters).'
  if (!REGISTRATION_NUMBER.test(values.registration_number.trim()))
    errors.registration_number = 'Use 3-64 letters, digits, spaces, "/", "-" or ".".'
  if (!values.hospital_type) errors.hospital_type = 'Choose the hospital type.'
  if (!values.ownership_type) errors.ownership_type = 'Choose the ownership.'
  if (!isValidEmail(values.email)) errors.email = 'Enter a valid email address.'
  if (!isValidPhone(values.phone)) errors.phone = 'Enter a valid phone number.'
  if (values.emergency_phone.trim() && !isValidPhone(values.emergency_phone))
    errors.emergency_phone = 'Enter a valid phone number or leave it empty.'
  if (values.website.trim() && !/^https?:\/\/[^\s.]+\.[^\s]+$/.test(values.website.trim()))
    errors.website = 'Enter a full address starting with https://'
  if (values.address_line.trim().length < 5) errors.address_line = 'Enter the street address.'
  if (values.city.trim().length < 2) errors.city = 'Enter the city.'
  if (values.state.trim().length < 2) errors.state = 'Enter the state.'
  if (!/^[A-Za-z0-9 -]{3,16}$/.test(values.postal_code.trim())) errors.postal_code = 'Enter a valid postal code.'
  if (values.country.trim().length < 2) errors.country = 'Enter the country.'
  const latitude = Number(values.latitude)
  if (values.latitude.trim() === '' || Number.isNaN(latitude) || latitude < -90 || latitude > 90)
    errors.latitude = 'Latitude must be between -90 and 90.'
  const longitude = Number(values.longitude)
  if (values.longitude.trim() === '' || Number.isNaN(longitude) || longitude < -180 || longitude > 180)
    errors.longitude = 'Longitude must be between -180 and 180.'
  return errors
}

const optional = (value: string): string | null => (value.trim() ? value.trim() : null)

export function hospitalPayload(values: HospitalFormValues): HospitalDetailsInput {
  return {
    name: values.name.trim(),
    registration_number: values.registration_number.trim(),
    hospital_type: values.hospital_type as HospitalType,
    ownership_type: values.ownership_type as OwnershipType,
    description: optional(values.description),
    email: values.email.trim(),
    phone: values.phone.trim(),
    emergency_phone: optional(values.emergency_phone),
    website: optional(values.website),
    address_line: values.address_line.trim(),
    city: values.city.trim(),
    state: values.state.trim(),
    postal_code: values.postal_code.trim(),
    country: values.country.trim(),
    latitude: Number(values.latitude),
    longitude: Number(values.longitude),
    open_24_hours: values.open_24_hours,
    operating_hours: optional(values.operating_hours),
    emergency_services_available: values.emergency_services_available,
  }
}
