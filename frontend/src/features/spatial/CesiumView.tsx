// Token-free 3D replay of the synthetic property (D-010). Lazy-loaded; one viewer per mount,
// disposed on unmount; entities keep stable IDs and are updated in place. Presentation only:
// the backend snapshot is authoritative and there is no second clock or simulator here.
import * as Cesium from 'cesium'
import 'cesium/Build/Cesium/Widgets/widgets.css'
import { useEffect, useRef } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import type { SpatialResponse } from '../../lib/api/client'
import { useUi } from '../../stores/ui'
import { ellipsoidHeight, zoneCentroid, zoneLabel } from './geo'
import { type IncidentMarker, ruleIcon, sevFill } from './incidents'

interface Props {
  data: SpatialResponse
  markers: IncidentMarker[]
  onFail: (reason: string) => void
  onReady?: (ms: number) => void
  /** Bumped by the parent's "Reset view" / "Focus drone" buttons. */
  command: { kind: 'home' | 'drone'; n: number } | null
}

type Scene = SpatialResponse['scene']

function enuFrame(scene: Scene) {
  const a = scene.anchor
  const frame = Cesium.Transforms.eastNorthUpToFixedFrame(Cesium.Cartesian3.fromDegrees(a.lon, a.lat, a.ground_ellipsoid_h_m))
  return (e: number, n: number, u = 0) => Cesium.Matrix4.multiplyByPoint(frame, new Cesium.Cartesian3(e, n, u), new Cesium.Cartesian3())
}

function homeView(viewer: Cesium.Viewer, scene: Scene) {
  const enu = enuFrame(scene)
  viewer.camera.lookAt(enu(100, 70), new Cesium.HeadingPitchRange(0.35, -0.75, 330))
  viewer.camera.lookAtTransform(Cesium.Matrix4.IDENTITY)
  viewer.scene.requestRender()
}

function buildStatic(viewer: Cesium.Viewer, scene: Scene) {
  const enu = enuFrame(scene)
  const h = scene.anchor.ground_ellipsoid_h_m
  const poly = (pts: [number, number][]) => new Cesium.PolygonHierarchy(pts.map(([e, n]) => enu(e, n)))
  for (const z of scene.zones) {
    if (z.zone_id === 'perimeter') {
      viewer.entities.add({
        id: `zone:${z.zone_id}`,
        polyline: { positions: [...z.polygon_enu, z.polygon_enu[0]].map(([e, n]) => enu(e, n, 0.3)), width: 2, material: Cesium.Color.fromCssColorString('#9BAEC4').withAlpha(0.6) },
      })
      continue
    }
    viewer.entities.add({
      id: `zone:${z.zone_id}`,
      polygon: {
        hierarchy: poly(z.polygon_enu as [number, number][]),
        height: h + 0.1,
        material: z.restricted ? new Cesium.StripeMaterialProperty({ evenColor: Cesium.Color.RED.withAlpha(0.35), oddColor: Cesium.Color.TRANSPARENT, repeat: 12 }) : Cesium.Color.fromCssColorString('#60A5FA').withAlpha(0.12),
        outline: true,
        outlineColor: z.restricted ? Cesium.Color.RED : Cesium.Color.fromCssColorString('#27364A'),
      },
    })
    const c = zoneCentroid(scene, z.zone_id)
    if (c)
      viewer.entities.add({
        id: `label:${z.zone_id}`,
        position: enu(c[0], c[1], 2),
        label: { text: zoneLabel(z), font: '13px system-ui', fillColor: Cesium.Color.fromCssColorString('#E5EDF7'), showBackground: true, backgroundColor: Cesium.Color.fromCssColorString('#121C2A').withAlpha(0.8), disableDepthTestDistance: Number.POSITIVE_INFINITY, scale: 0.9 },
      })
  }
  for (const b of scene.buildings)
    viewer.entities.add({
      id: `building:${b.building_id}`,
      polygon: { hierarchy: poly(b.footprint_enu as [number, number][]), height: h, extrudedHeight: h + b.height_m, material: Cesium.Color.fromCssColorString('#27364A'), outline: true, outlineColor: Cesium.Color.fromCssColorString('#9BAEC4') },
    })
  viewer.entities.add({
    id: 'dock',
    position: enu(scene.dock_enu[0], scene.dock_enu[1], 0.5),
    box: { dimensions: new Cesium.Cartesian3(4, 4, 1), material: Cesium.Color.fromCssColorString('#6FBF8E') },
  })
}

/** Billboard image (data URI): the same severity disc and rule icon as the 2D schematic. */
const images = new Map<string, string>()
function markerImage(ruleId: string, severity: string): string {
  const key = `${ruleId}|${severity}`
  const hit = images.get(key)
  if (hit) return hit
  const Icon = ruleIcon(ruleId)
  const icon = renderToStaticMarkup(<Icon size={20} color="#0b111b" strokeWidth={2.25} />)
  const ring = severity === 'CRITICAL' ? '<circle cx="16" cy="16" r="15" fill="none" stroke="#e5edf7" stroke-width="2"/>' : ''
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32"><circle cx="16" cy="16" r="13.5" fill="${sevFill(severity)}" stroke="#0b111b" stroke-width="1.5"/>${ring}<g transform="translate(6 6)">${icon}</g></svg>`
  const uri = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`
  images.set(key, uri)
  return uri
}

function updateDynamic(viewer: Cesium.Viewer, data: SpatialResponse, markers: IncidentMarker[]) {
  const { scene, snapshot } = data
  const enu = enuFrame(scene)
  const pos = snapshot.trail
    .filter((t) => t.lat != null && t.lon != null)
    .map((t) => Cesium.Cartesian3.fromDegrees(t.lon as number, t.lat as number, ellipsoidHeight(scene.anchor, t.altitude_m ?? 0)))
  const trail = viewer.entities.getById('trail')
  if (pos.length >= 2) {
    if (trail?.polyline) trail.polyline.positions = new Cesium.ConstantProperty(pos)
    else viewer.entities.add({ id: 'trail', polyline: { positions: pos, width: 2, material: Cesium.Color.fromCssColorString('#60A5FA') } })
  } else if (trail) viewer.entities.remove(trail)
  const drone = viewer.entities.getById('drone')
  const last = pos.at(-1)
  if (last) {
    if (drone) drone.position = new Cesium.ConstantPositionProperty(last)
    else viewer.entities.add({ id: 'drone', position: last, point: { pixelSize: 12, color: Cesium.Color.WHITE, outlineColor: Cesium.Color.fromCssColorString('#60A5FA'), outlineWidth: 2 }, label: { text: 'drone', font: '12px system-ui', pixelOffset: new Cesium.Cartesian2(0, -18), disableDepthTestDistance: Number.POSITIVE_INFINITY } })
  } else if (drone) viewer.entities.remove(drone)
  // Incident markers (incidents.ts): zone centroid ("approximate zone location") or, for drone-health
  // alerts, the drone's accepted position at the alert time. Updated in place by stable ID.
  const want = new Set<string>()
  for (const m of markers) {
    const id = `incident:${m.id}`
    want.add(id)
    const position = enu(m.e, m.n, 14)
    const existing = viewer.entities.getById(id)
    if (existing) existing.position = new Cesium.ConstantPositionProperty(position)
    else
      viewer.entities.add({
        id,
        name: m.label,
        position,
        // No in-canvas text: seven labels overlap; the same labels are the buttons below the map.
        billboard: { image: markerImage(m.ruleId, m.severity), width: 30, height: 30, disableDepthTestDistance: Number.POSITIVE_INFINITY },
      })
  }
  for (const e of [...viewer.entities.values]) if (e.id.startsWith('incident:') && !want.has(e.id)) viewer.entities.remove(e)
  viewer.scene.requestRender()
}

export default function CesiumView({ data, markers, onFail, onReady, command }: Props) {
  const el = useRef<HTMLDivElement>(null)
  const viewerRef = useRef<Cesium.Viewer | null>(null)
  const focusZone = useUi((s) => s.focusZone)
  const openDrawer = useUi((s) => s.openDrawer)
  const sceneRef = useRef(data.scene)

  // Viewer lifecycle: created once per mount, destroyed on unmount (StrictMode-safe).
  useEffect(() => {
    if (!el.current) return
    const t0 = performance.now()
    let viewer: Cesium.Viewer
    try {
      viewer = new Cesium.Viewer(el.current, {
        baseLayer: false, // no remote imagery
        terrainProvider: new Cesium.EllipsoidTerrainProvider(), // no remote terrain
        geocoder: false,
        baseLayerPicker: false,
        homeButton: false,
        sceneModePicker: false,
        navigationHelpButton: false,
        animation: false,
        timeline: false,
        fullscreenButton: false,
        infoBox: false,
        selectionIndicator: false,
        requestRenderMode: true,
        maximumRenderTimeChange: Infinity,
      })
    } catch (e) {
      onFail(`3D unavailable (${e instanceof Error ? e.message.split('\n')[0] : 'WebGL error'})`)
      return
    }
    viewer.scene.globe.baseColor = Cesium.Color.fromCssColorString('#182435')
    if (viewer.scene.skyAtmosphere) viewer.scene.skyAtmosphere.show = false
    viewer.scene.backgroundColor = Cesium.Color.fromCssColorString('#0B111B')
    viewer.scene.renderError.addEventListener(() => onFail('3D rendering error'))
    buildStatic(viewer, sceneRef.current)
    homeView(viewer, sceneRef.current)
    const handler = new Cesium.ScreenSpaceEventHandler(viewer.scene.canvas)
    handler.setInputAction((m: { position: Cesium.Cartesian2 }) => {
      const picked = viewer.scene.pick(m.position)
      const id = picked?.id?.id as string | undefined
      if (id?.startsWith('incident:')) openDrawer({ kind: 'alert', id: id.slice(9) })
    }, Cesium.ScreenSpaceEventType.LEFT_CLICK)
    viewerRef.current = viewer
    onReady?.(Math.round(performance.now() - t0))
    return () => {
      handler.destroy()
      viewerRef.current = null
      if (!viewer.isDestroyed()) viewer.destroy()
    }
  }, [onFail, onReady, openDrawer])

  useEffect(() => {
    const v = viewerRef.current
    if (v && !v.isDestroyed()) updateDynamic(v, data, markers)
  }, [data, markers])

  useEffect(() => {
    const v = viewerRef.current
    if (!v || v.isDestroyed() || !focusZone) return
    const c = zoneCentroid(data.scene, focusZone)
    if (!c) return
    const enu = enuFrame(data.scene)
    v.camera.flyToBoundingSphere(new Cesium.BoundingSphere(enu(c[0], c[1]), 30), { duration: 0.8, offset: new Cesium.HeadingPitchRange(0.35, -0.7, 120) })
  }, [focusZone, data.scene])

  useEffect(() => {
    const v = viewerRef.current
    if (!v || v.isDestroyed() || !command) return
    if (command.kind === 'home') homeView(v, data.scene)
    else {
      const d = v.entities.getById('drone')
      const p = d?.position?.getValue(Cesium.JulianDate.now())
      if (p) v.camera.flyToBoundingSphere(new Cesium.BoundingSphere(p, 10), { duration: 0.8, offset: new Cesium.HeadingPitchRange(0.35, -0.6, 90) })
    }
  }, [command, data.scene])

  return <div ref={el} className="aspect-[16/10] w-full overflow-hidden rounded" aria-label="3D synthetic property view (mouse: orbit, pan, zoom)" />
}
