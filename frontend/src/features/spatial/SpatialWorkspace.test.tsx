import { fireEvent, screen } from '@testing-library/react'
import { useEffect } from 'react'
import { afterEach, vi } from 'vitest'
import { useUi } from '../../stores/ui'
import { renderWithMission, snapshot, spatial, stubFetch } from '../../test/helpers'
import { SpatialWorkspace } from './SpatialWorkspace'

// Simulates a WebGL initialization failure inside the lazy 3D module.
vi.mock('./CesiumView', () => ({
  default: function FailingCesium({ onFail }: { onFail: (r: string) => void }) {
    useEffect(() => onFail('3D unavailable (WebGL error)'), [onFail])
    return null
  },
}))

afterEach(() => vi.unstubAllGlobals())

test('3D failure falls back to the 2D schematic with a notice; actions still work', async () => {
  useUi.setState({ spatialMode: '2d', drawer: null, viewIndex: null })
  stubFetch([
    ['GET', /\/spatial$/, () => spatial()],
    ['GET', /\/frames$/, () => ({ items: [], total: 0, limit: 1, offset: 0 })],
  ])
  renderWithMission(<SpatialWorkspace />, snapshot({ latest: null }))
  expect(await screen.findByRole('img', { name: /property schematic/ })).toBeInTheDocument()
  fireEvent.click(screen.getByRole('tab', { name: '3D property' }))
  expect(await screen.findByText(/3D unavailable \(WebGL error\)\. Showing the 2D schematic/)).toBeInTheDocument()
  expect(screen.getByRole('tab', { name: '3D property' })).toBeDisabled()
  expect(screen.getByRole('img', { name: /property schematic/ })).toBeInTheDocument()
  // Incident marker action reachable without the canvas, labelled as approximate.
  fireEvent.click(screen.getByRole('button', { name: /Potential nighttime loitering: approximate zone location/ }))
  expect(useUi.getState().drawer).toEqual({ kind: 'alert', id: 'AL-1' })
})
