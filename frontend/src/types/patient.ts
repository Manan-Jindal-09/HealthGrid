/** Mirrors backend/app/modules/patients/schemas.py. */
export type PatientSex = 'female' | 'male' | 'intersex' | 'unknown'
export type BloodGroup = 'A+' | 'A-' | 'B+' | 'B-' | 'AB+' | 'AB-' | 'O+' | 'O-'

export const SEX_LABELS: Record<PatientSex, string> = {
  female: 'Female',
  male: 'Male',
  intersex: 'Intersex',
  unknown: 'Prefer not to say',
}
export const BLOOD_GROUPS: BloodGroup[] = ['A+', 'A-', 'B+', 'B-', 'AB+', 'AB-', 'O+', 'O-']

export interface GeoPoint {
  latitude: number
  longitude: number
}

export interface PatientProfile {
  id: string
  user_id: string
  full_name: string
  email: string
  phone: string | null
  date_of_birth: string | null
  sex: PatientSex | null
  blood_group: BloodGroup | null
  address_line: string | null
  city: string | null
  state: string | null
  postal_code: string | null
  emergency_contact_name: string | null
  emergency_contact_phone: string | null
  medical_notes: string | null
  default_location: GeoPoint | null
  completion: { percent: number; missing: string[] }
  created_at: string
  updated_at: string
}

export type PatientProfileUpdate = Partial<
  Omit<PatientProfile, 'id' | 'user_id' | 'email' | 'completion' | 'created_at' | 'updated_at'>
>

export const COMPLETION_LABELS: Record<string, string> = {
  phone: 'Phone number',
  date_of_birth: 'Date of birth',
  city: 'City',
  emergency_contact_name: 'Emergency contact name',
  emergency_contact_phone: 'Emergency contact phone',
  default_location: 'Default location',
}
