import type { TerminalPoint } from './terminalGeometry'

export const TERMINAL_VIEW_WIDTH = 1200
export const TERMINAL_VIEW_HEIGHT = 720
export const MIN_TERMINAL_ZOOM = 1
export const MAX_TERMINAL_ZOOM = 3
export const TERMINAL_ZOOM_STEP = 0.25

export interface TerminalViewport {
  zoom: number
  panX: number
  panY: number
}

export const INITIAL_TERMINAL_VIEWPORT: TerminalViewport = { zoom: 1, panX: 0, panY: 0 }

export function clampViewport(viewport: TerminalViewport): TerminalViewport {
  const zoom = Math.min(MAX_TERMINAL_ZOOM, Math.max(MIN_TERMINAL_ZOOM, viewport.zoom))
  const halfWidth = TERMINAL_VIEW_WIDTH / 2
  const halfHeight = TERMINAL_VIEW_HEIGHT / 2
  const minPanX = TERMINAL_VIEW_WIDTH - (halfWidth + (TERMINAL_VIEW_WIDTH - halfWidth) * zoom)
  const maxPanX = halfWidth * (zoom - 1)
  const minPanY = TERMINAL_VIEW_HEIGHT - (halfHeight + (TERMINAL_VIEW_HEIGHT - halfHeight) * zoom)
  const maxPanY = halfHeight * (zoom - 1)

  return {
    zoom,
    panX: Math.min(maxPanX, Math.max(minPanX, viewport.panX)),
    panY: Math.min(maxPanY, Math.max(minPanY, viewport.panY)),
  }
}

export function worldPointAt(viewport: TerminalViewport, screenPoint: TerminalPoint): TerminalPoint {
  return {
    x: (screenPoint.x - viewport.panX - TERMINAL_VIEW_WIDTH / 2) / viewport.zoom + TERMINAL_VIEW_WIDTH / 2,
    y: (screenPoint.y - viewport.panY - TERMINAL_VIEW_HEIGHT / 2) / viewport.zoom + TERMINAL_VIEW_HEIGHT / 2,
  }
}

export function zoomViewportAt(
  current: TerminalViewport,
  requestedZoom: number,
  screenAnchor: TerminalPoint,
): TerminalViewport {
  const currentViewport = clampViewport(current)
  const zoom = Math.min(MAX_TERMINAL_ZOOM, Math.max(MIN_TERMINAL_ZOOM, requestedZoom))
  const worldAnchor = worldPointAt(currentViewport, screenAnchor)

  return viewportForWorldAnchor(zoom, worldAnchor, screenAnchor)
}

export function viewportForWorldAnchor(
  requestedZoom: number,
  worldAnchor: TerminalPoint,
  screenAnchor: TerminalPoint,
): TerminalViewport {
  const zoom = Math.min(MAX_TERMINAL_ZOOM, Math.max(MIN_TERMINAL_ZOOM, requestedZoom))
  return clampViewport({
    zoom,
    panX: screenAnchor.x - TERMINAL_VIEW_WIDTH / 2 - zoom * (worldAnchor.x - TERMINAL_VIEW_WIDTH / 2),
    panY: screenAnchor.y - TERMINAL_VIEW_HEIGHT / 2 - zoom * (worldAnchor.y - TERMINAL_VIEW_HEIGHT / 2),
  })
}

export function panViewportBy(viewport: TerminalViewport, delta: TerminalPoint): TerminalViewport {
  return clampViewport({ ...viewport, panX: viewport.panX + delta.x, panY: viewport.panY + delta.y })
}

export function viewportTransform(viewport: TerminalViewport): string {
  const { zoom, panX, panY } = clampViewport(viewport)
  return `translate(${panX} ${panY}) translate(600 360) scale(${zoom}) translate(-600 -360)`
}
