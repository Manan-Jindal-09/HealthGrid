import { API_BASE_URL } from '../api'
import { getRealtimeTicket } from '../realtime.service'
import { RealtimeClient, websocketUrl } from './websocket'

/** The app's real-time client. Tests replace this module with a fake. */
export function createRealtimeClient(): RealtimeClient {
  return new RealtimeClient({ getTicket: getRealtimeTicket, url: () => websocketUrl(API_BASE_URL) })
}
