import { apiClient, toApiError } from './api'

export interface RealtimeTicket {
  ticket: string
  expires_in: number
  websocket_path: string
}

/**
 * POST /api/realtime/ticket: a single-use, 30-second ticket for opening the
 * WebSocket. Goes through apiClient, so an expired access token is refreshed first.
 */
export async function getRealtimeTicket(): Promise<string> {
  try {
    const response = await apiClient.post<RealtimeTicket>('/realtime/ticket')
    return response.data.ticket
  } catch (error) {
    throw toApiError(error)
  }
}
