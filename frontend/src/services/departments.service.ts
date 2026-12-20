import type { Department, DepartmentPayload } from '../types/hospital'
import { apiClient } from './api'
import { cleanParams, unwrap } from './request'

export function listDepartments(params: { q?: string; include_inactive?: boolean } = {}): Promise<Department[]> {
  return unwrap(apiClient.get<Department[]>('/hospitals/me/departments', { params: cleanParams(params) }))
}

export function createDepartment(payload: DepartmentPayload): Promise<Department> {
  return unwrap(apiClient.post<Department>('/hospitals/me/departments', payload))
}

export function updateDepartment(id: string, payload: DepartmentPayload): Promise<Department> {
  return unwrap(apiClient.patch<Department>(`/departments/${id}`, payload))
}

export async function deleteDepartment(id: string): Promise<void> {
  await unwrap(apiClient.delete(`/departments/${id}`))
}
