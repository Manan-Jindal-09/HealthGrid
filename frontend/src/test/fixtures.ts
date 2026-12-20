/** Synthetic fixtures for Stage 3 frontend tests (mirror the backend response shapes). */
import type { Department, HospitalPrivate, Page, Specialist } from '../types/hospital'
import type { Resource, ResourceHistoryEntry, ResourceSummary } from '../types/resource'

export function page<T>(items: T[], overrides: Partial<Page<T>> = {}): Page<T> {
  return { items, total: items.length, page: 1, page_size: 20, pages: items.length ? 1 : 0, ...overrides }
}

export function makeHospital(overrides: Partial<HospitalPrivate> = {}): HospitalPrivate {
  return {
    id: 'hospital-1',
    name: 'Sunrise Hospital',
    hospital_type: 'multispecialty_hospital',
    ownership_type: 'private',
    description: null,
    phone: '+91 20 4000 1000',
    emergency_phone: null,
    website: null,
    address_line: '12 Example Road',
    city: 'Pune',
    state: 'Maharashtra',
    postal_code: '411005',
    country: 'India',
    latitude: 18.5308,
    longitude: 73.8475,
    open_24_hours: true,
    operating_hours: null,
    emergency_services_available: true,
    verification_status: 'approved',
    verified_at: '2026-12-17T08:00:00Z',
    is_simulated: false,
    registration_number: 'MH-PUNE-2026-0001',
    email: 'contact@sunrise.example',
    verification_notes: null,
    rejection_reason: null,
    submitted_at: '2026-12-16T08:00:00Z',
    is_active: true,
    created_at: '2026-12-16T08:00:00Z',
    updated_at: '2026-12-17T08:00:00Z',
    identity_editable: false,
    profile_editable: true,
    department_count: 3,
    specialist_count: 7,
    resource_count: 4,
    ...overrides,
  }
}

export function makeResource(overrides: Partial<Resource> = {}): Resource {
  return {
    id: 'resource-icu',
    hospital_id: 'hospital-1',
    resource_type: 'icu_bed',
    category: 'icu_beds',
    tracking_mode: 'count',
    resource_name: 'ICU beds',
    description: null,
    unit: 'beds',
    total_quantity: 20,
    occupied_quantity: 15,
    reserved_quantity: 2,
    out_of_service_quantity: 1,
    available_quantity: 2,
    operational_status: null,
    verification_status: 'hospital_reported',
    freshness_status: 'fresh',
    verification_feedback: null,
    data_source: 'hospital_admin',
    last_updated_at: new Date().toISOString(),
    last_updated_by_name: 'Asha Kulkarni',
    last_verified_at: null,
    version: 3,
    is_active: true,
    is_simulated: false,
    created_at: '2026-12-16T08:00:00Z',
    updated_at: '2026-12-17T08:00:00Z',
    ...overrides,
  }
}

export function makeHistoryEntry(overrides: Partial<ResourceHistoryEntry> = {}): ResourceHistoryEntry {
  return {
    id: 1,
    resource_id: 'resource-icu',
    resource_name: 'ICU beds',
    resource_type: 'icu_bed',
    change_type: 'availability_updated',
    change_source: 'hospital_admin',
    changed_by_id: 'user-1',
    changed_by_name: 'Asha Kulkarni',
    previous_total: 20,
    new_total: 20,
    previous_occupied: 14,
    new_occupied: 15,
    previous_reserved: 2,
    new_reserved: 2,
    previous_out_of_service: 1,
    new_out_of_service: 1,
    previous_available: 3,
    new_available: 2,
    previous_operational_status: null,
    new_operational_status: null,
    change_reason: 'One admission',
    resource_version: 3,
    created_at: '2026-12-17T09:00:00Z',
    ...overrides,
  }
}

export function makeSummary(overrides: Partial<ResourceSummary> = {}): ResourceSummary {
  return {
    hospital_id: 'hospital-1',
    active_resource_count: 2,
    inactive_resource_count: 0,
    categories: [
      { category: 'general_beds', label: 'General beds', tracking_mode: 'count', resource_count: 1, total_quantity: 80, available_quantity: 23, operational_count: 0 },
      { category: 'icu_beds', label: 'ICU beds', tracking_mode: 'count', resource_count: 1, total_quantity: 20, available_quantity: 2, operational_count: 0 },
      { category: 'ventilators', label: 'Ventilators', tracking_mode: 'count', resource_count: 0, total_quantity: 0, available_quantity: 0, operational_count: 0 },
    ],
    freshness_counts: { fresh: 1, aging: 0, stale: 1, unknown: 0 },
    verification_counts: { hospital_reported: 1, pending_verification: 0, verified: 1, disputed: 0 },
    needs_update: [
      { id: 'resource-beds', resource_name: 'General ward beds', resource_type: 'general_bed', freshness_status: 'stale', last_updated_at: '2026-12-17T01:00:00Z' },
    ],
    last_resource_update_at: new Date().toISOString(),
    recent_changes: [makeHistoryEntry()],
    fresh_within_minutes: 30,
    stale_after_minutes: 120,
    ...overrides,
  }
}

export function makeDepartment(overrides: Partial<Department> = {}): Department {
  return {
    id: 'dept-cardio',
    hospital_id: 'hospital-1',
    name: 'Cardiology',
    description: null,
    floor_or_location: 'Block B',
    is_active: true,
    active_specialist_count: 2,
    specialist_count: 2,
    created_at: '2026-12-16T08:00:00Z',
    updated_at: '2026-12-16T08:00:00Z',
    ...overrides,
  }
}

export function makeSpecialist(overrides: Partial<Specialist> = {}): Specialist {
  return {
    id: 'spec-1',
    hospital_id: 'hospital-1',
    department_id: 'dept-cardio',
    department_name: 'Cardiology',
    department_is_active: true,
    full_name: 'Dr. Meera Iyer',
    specialization: 'Interventional cardiology',
    qualification: 'MBBS, MD, DM',
    experience_years: 12,
    consultation_fee: '800.00',
    phone: null,
    availability_status: 'on_call',
    is_active: true,
    created_at: '2026-12-16T08:00:00Z',
    updated_at: '2026-12-16T08:00:00Z',
    ...overrides,
  }
}
