import * as Cesium from 'cesium'
import 'cesium/Build/Cesium/Widgets/widgets.css'
const t0 = performance.now()
Cesium.Ion.defaultAccessToken = undefined
const anchor = { lon: -20.0, lat: -30.0, h: 50.0 } // SYNTHETIC anchor (open South Atlantic)
try {
  const viewer = new Cesium.Viewer('c', {
    baseLayer: false, terrainProvider: new Cesium.EllipsoidTerrainProvider(),
    geocoder: false, baseLayerPicker: false, homeButton: false, sceneModePicker: false,
    navigationHelpButton: false, animation: false, timeline: false, fullscreenButton: false,
    infoBox: false, selectionIndicator: false, requestRenderMode: true,
  })
  viewer.scene.globe.baseColor = Cesium.Color.fromCssColorString('#182435')
  const frame = Cesium.Transforms.eastNorthUpToFixedFrame(Cesium.Cartesian3.fromDegrees(anchor.lon, anchor.lat, anchor.h))
  const enu = (e, n, u = 0) => Cesium.Matrix4.multiplyByPoint(frame, new Cesium.Cartesian3(e, n, u), new Cesium.Cartesian3())
  const carto = (e, n) => { const c = Cesium.Cartographic.fromCartesian(enu(e, n)); return [Cesium.Math.toDegrees(c.longitude), Cesium.Math.toDegrees(c.latitude)] }
  const rect = (e0, n0, e1, n1) => Cesium.Cartesian3.fromDegreesArray([carto(e0,n0), carto(e1,n0), carto(e1,n1), carto(e0,n1)].flat())
  viewer.entities.add({ id: 'warehouse', polygon: { hierarchy: rect(20, 20, 60, 50), height: anchor.h, extrudedHeight: anchor.h + 9, material: Cesium.Color.fromCssColorString('#27364A') } })
  viewer.entities.add({ id: 'zone-restricted', polygon: { hierarchy: rect(10, 10, 70, 60), height: anchor.h, material: Cesium.Color.RED.withAlpha(0.15), outline: true, outlineColor: Cesium.Color.RED } })
  viewer.entities.add({ id: 'drone', position: enu(0, 0, 30), point: { pixelSize: 12, color: Cesium.Color.fromCssColorString('#60A5FA') } })
  viewer.camera.lookAt(enu(40, 35), new Cesium.HeadingPitchRange(0.4, -0.6, 220))
  viewer.scene.requestRender()
  const gl = viewer.scene.context._gl
  window.__spike = { ok: true, webgl2: viewer.scene.context.webgl2, renderer: gl.getParameter(gl.RENDERER), initMs: Math.round(performance.now() - t0), version: Cesium.VERSION }
} catch (e) { window.__spike = { ok: false, error: String(e) } }
