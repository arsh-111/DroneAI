import { ellipsoidHeight, toEnu, zoneCentroid } from './geo'
import type { PropertyScene } from '../../lib/api/client'

const anchor = { lon: -20, lat: -30, ground_ellipsoid_h_m: 50 }

// Reference values from sentinel.spatial.enu_to_wgs84 (exact ECEF transform).
test.each([
  [-19.998963596, -29.9995489494, 100, 50],
  [-19.9979272219, -29.9987370613, 200, 140],
  [-20, -30, 0, 0],
])('toEnu(%f, %f) ~ (%f, %f) within 5 cm', (lon, lat, e, n) => {
  const [ge, gn] = toEnu(anchor, lon, lat)
  expect(Math.abs(ge - e)).toBeLessThan(0.05)
  expect(Math.abs(gn - n)).toBeLessThan(0.05)
})

test('altitude is above synthetic ground, not ellipsoid height', () => {
  expect(ellipsoidHeight(anchor, 40)).toBe(90)
})

test('zone centroid; unknown zone has no marker', () => {
  const scene = {
    zones: [{ zone_id: 'garage', name: 'Garage', restricted: false, polygon_enu: [[0, 0], [10, 0], [10, 20], [0, 20]] }],
  } as unknown as PropertyScene
  expect(zoneCentroid(scene, 'garage')).toEqual([5, 10])
  expect(zoneCentroid(scene, null)).toBeNull()
  expect(zoneCentroid(scene, 'nowhere')).toBeNull()
})
