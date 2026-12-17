import '@testing-library/jest-dom/vitest'
import { cleanup, configure } from '@testing-library/react'
import { afterEach } from 'vitest'

// Lazy-loaded routes (code splitting) are compiled by Vitest on first use.
configure({ asyncUtilTimeout: 15000 })

afterEach(() => {
  cleanup()
})
