// One coordinate contract (docs/ARCHITECTURE.md §4): WGS84 lon/lat, altitude_m above synthetic
// ground; the scene is local ENU meters around the synthetic anchor.
import type { PropertyScene } from '../../lib/api/client'

const A = 6378137.0
const E2 = 6.69437999014e-3

/** lon/lat -> local east/north meters. Tangent-plane approximation with WGS84 radii of curvature:
 * error < 1 cm inside the 200 x 140 m synthetic property (tested against the backend transform). */
export function toEnu(anchor: PropertyScene['anchor'], lon: number, lat: number): [number, number] {
  const phi = (anchor.lat * Math.PI) / 180
  const s = 1 - E2 * Math.sin(phi) ** 2
  const nRad = A / Math.sqrt(s) // prime vertical
  const mRad = (A * (1 - E2)) / s ** 1.5 // meridional
  const e = (((lon - anchor.lon) * Math.PI) / 180) * nRad * Math.cos(phi)
  const n = (((lat - anchor.lat) * Math.PI) / 180) * mRad
  return [e, n]
}

/** Drone altitude is above synthetic ground; Cesium needs ellipsoid height (never treat AGL as it). */
export const ellipsoidHeight = (anchor: PropertyScene['anchor'], altitudeM: number) =>
  anchor.ground_ellipsoid_h_m + altitudeM

export function zoneCentroid(scene: PropertyScene, zoneId: string | null | undefined): [number, number] | null {
  const z = scene.zones.find((x) => x.zone_id === zoneId)
  if (!z) return null
  const pts = z.polygon_enu
  return [pts.reduce((s, p) => s + p[0], 0) / pts.length, pts.reduce((s, p) => s + p[1], 0) / pts.length]
}

/** Restricted zones are always labelled as such (never color-only), without doubling the suffix. */
export const zoneLabel = (z: { name: string; restricted: boolean }) =>
  z.restricted && !/restricted/i.test(z.name) ? `${z.name} (restricted)` : z.name
