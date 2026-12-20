import '@testing-library/jest-dom/vitest'
import { cleanup, configure } from '@testing-library/react'
import { afterEach, vi } from 'vitest'
import { realtime } from './realtime'

// Lazy-loaded routes (code splitting) are compiled by Vitest on first use.
configure({ asyncUtilTimeout: 15000 })

// No real WebSockets in tests: the real RealtimeClient runs on a fake socket.
vi.mock('../services/realtime/client', async () => {
  const { createFakeRealtimeClient } = await import('./realtime')
  return { createRealtimeClient: createFakeRealtimeClient }
})

afterEach(() => {
  cleanup()
  realtime.reset()
})
