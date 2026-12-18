import type { AuditEntry, AuditQuery } from '../types/audit'
import type { Page } from '../types/hospital'
import { apiClient } from './api'
import { cleanParams, unwrap } from './request'

/** GET /api/audit-logs, already scoped by the server to what the caller may see. */
export function listAuditLogs(query: AuditQuery = {}): Promise<Page<AuditEntry>> {
  return unwrap(apiClient.get<Page<AuditEntry>>('/audit-logs', { params: cleanParams({ ...query }) }))
}
