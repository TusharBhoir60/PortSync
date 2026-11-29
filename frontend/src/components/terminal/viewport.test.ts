import { describe, expect, it } from 'vitest'
import {
  INITIAL_TERMINAL_VIEWPORT,
  MAX_TERMINAL_ZOOM,
  MIN_TERMINAL_ZOOM,
  clampViewport,
  panViewportBy,
  viewportForWorldAnchor,
  viewportTransform,
  worldPointAt,
  zoomViewportAt,
} from './viewport'

describe('terminal viewport calculations', () => {
  it('starts centered at 1x and clamps zoom to the documented range', () => {
    expect(INITIAL_TERMINAL_VIEWPORT).toEqual({ zoom: 1, panX: 0, panY: 0 })
    expect(clampViewport({ zoom: 8, panX: 9000, panY: 9000 })).toEqual({ zoom: MAX_TERMINAL_ZOOM, panX: 1200, panY: 720 })
    expect(clampViewport({ zoom: 0.2, panX: -100, panY: -100 })).toEqual({ zoom: MIN_TERMINAL_ZOOM, panX: 0, panY: 0 })
  })

  it('keeps the world point under a zoom anchor fixed when bounds allow', () => {
    const anchor = { x: 420, y: 270 }
    const zoomed = zoomViewportAt(INITIAL_TERMINAL_VIEWPORT, 2, anchor)

    expect(worldPointAt(zoomed, anchor)).toEqual(anchor)
    expect(zoomViewportAt(zoomed, 0.5, anchor)).toEqual(INITIAL_TERMINAL_VIEWPORT)
  })

  it('moves an anchored world point when a pinch centroid moves', () => {
    const initial = { zoom: 1.5, panX: 0, panY: 0 }
    const worldAnchor = { x: 420, y: 270 }
    const screenAnchor = { x: 360, y: 225 }
    const next = viewportForWorldAnchor(2, worldAnchor, screenAnchor)

    expect(worldPointAt(next, screenAnchor)).toEqual(worldAnchor)
    expect(next.zoom).toBe(2)
    expect(initial.zoom).toBe(1.5)
  })

  it('clamps panning at zoom limits so the terminal remains within the viewport', () => {
    expect(panViewportBy(INITIAL_TERMINAL_VIEWPORT, { x: 500, y: -500 })).toEqual(INITIAL_TERMINAL_VIEWPORT)
    expect(panViewportBy({ zoom: 2, panX: 0, panY: 0 }, { x: 10000, y: -10000 })).toEqual({ zoom: 2, panX: 600, panY: -360 })
  })

  it('returns the stable centered transform for the initial viewport', () => {
    expect(viewportTransform(INITIAL_TERMINAL_VIEWPORT)).toBe('translate(0 0) translate(600 360) scale(1) translate(-600 -360)')
  })
})
