/** Map tile settings shared by every Leaflet map (build-time, VITE_MAP_TILE_URL). */

// OpenStreetMap's own tile servers are fine for development and small demos only; see
// https://operations.osmfoundation.org/policies/tiles/. A production deployment can point
// VITE_MAP_TILE_URL at its own or a commercial tile service (and allow it in the CSP).
export const MAP_TILE_URL: string =
  import.meta.env.VITE_MAP_TILE_URL || 'https://tile.openstreetmap.org/{z}/{x}/{y}.png'

export const MAP_ATTRIBUTION =
  '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
