import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it } from 'vitest'
import { TerminalMap } from './TerminalMap'

afterEach(cleanup)

function getSvg() {
  return screen.getByRole('group', { name: /PortSync schematic terminal layout/ }) as unknown as SVGSVGElement
}

function giveSvgSize(svg: SVGElement) {
  Object.defineProperty(svg, 'getBoundingClientRect', {
    configurable: true,
    value: () => ({ x: 0, y: 0, left: 0, top: 0, right: 1200, bottom: 720, width: 1200, height: 720, toJSON: () => ({}) }),
  })
}

function firePointer(
  element: Element,
  type: 'pointerdown' | 'pointermove' | 'pointerup',
  values: { pointerId: number; pointerType: string; clientX: number; clientY: number; button?: number },
) {
  const event = new Event(type, { bubbles: true, cancelable: true })
  for (const [key, value] of Object.entries({ ...values, button: values.button ?? 0, isPrimary: true })) {
    Object.defineProperty(event, key, { value })
  }
  fireEvent(element, event)
}

describe('terminal viewport controls', () => {
  it('starts at 100% and disables zoom out and reset at the initial view', () => {
    const { container } = render(<TerminalMap />)
    const svg = getSvg()
    const water = svg.querySelector('[data-region="harbor-water"]')

    expect(screen.getByLabelText('Current zoom level')).toHaveTextContent('100%')
    expect(screen.getByRole('button', { name: 'Zoom out' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Zoom in' })).toBeEnabled()
    expect(screen.getByRole('button', { name: 'Reset view' })).toBeDisabled()
    expect(getSvg().querySelector('g[clip-path] > g')?.getAttribute('transform')).toContain('scale(1)')
    fireEvent.click(screen.getByRole('button', { name: 'Zoom in' }))
    expect(container.querySelector('[data-region="harbor-water"]')).toBe(water)
  })

  it('zooms in/out in bounded increments and resets without clearing equipment selection', () => {
    render(<TerminalMap />)
    const selectedCrane = screen.getByRole('button', { name: 'Select CRANE-01' })
    fireEvent.click(selectedCrane)

    const zoomIn = screen.getByRole('button', { name: 'Zoom in' })
    for (let step = 0; step < 12; step += 1) fireEvent.click(zoomIn)
    expect(screen.getByLabelText('Current zoom level')).toHaveTextContent('300%')
    expect(zoomIn).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Zoom out' })).toBeEnabled()

    fireEvent.click(screen.getByRole('button', { name: 'Zoom out' }))
    expect(screen.getByLabelText('Current zoom level')).toHaveTextContent('275%')
    fireEvent.click(screen.getByRole('button', { name: 'Reset view' }))
    expect(screen.getByLabelText('Current zoom level')).toHaveTextContent('100%')
    expect(selectedCrane).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByRole('complementary', { name: 'CRANE-01' })).toBeInTheDocument()
  })

  it('uses modified wheel input for pointer-centered zoom and leaves ordinary wheel scrolling alone', () => {
    render(<TerminalMap />)
    const svg = getSvg()
    giveSvgSize(svg)
    fireEvent.wheel(svg, { deltaY: -100, clientX: 360, clientY: 250 })
    expect(screen.getByLabelText('Current zoom level')).toHaveTextContent('100%')

    fireEvent.wheel(svg, { ctrlKey: true, deltaY: -100, clientX: 360, clientY: 250 })
    expect(screen.getByLabelText('Current zoom level')).toHaveTextContent('111%')
    const transform = svg.querySelector('g[clip-path] > g')?.getAttribute('transform')
    expect(transform).toMatch(/translate\((?!0 0)[^)]+\)/)
    expect(transform).toContain('scale(1.105')

    fireEvent.click(screen.getByRole('button', { name: 'Reset view' }))
    const crane = screen.getByRole('button', { name: 'Select CRANE-01' })
    fireEvent.wheel(crane, { ctrlKey: true, deltaY: -200, clientX: 360, clientY: 250 })
    expect(screen.getByLabelText('Current zoom level')).toHaveTextContent('100%')
  })

  it('pans with a pointer drag, clamps the view, and keeps the selected equipment and drawer', () => {
    render(<TerminalMap />)
    const svg = getSvg()
    giveSvgSize(svg)
    fireEvent.click(screen.getByRole('button', { name: 'Zoom in' }))
    fireEvent.click(screen.getByRole('button', { name: 'Select TRUCK-04' }))
    const transformLayer = svg.querySelector('g[clip-path] > g')

    firePointer(svg, 'pointerdown', { pointerId: 1, pointerType: 'mouse', button: 0, clientX: 600, clientY: 360 })
    firePointer(svg, 'pointermove', { pointerId: 1, pointerType: 'mouse', clientX: 800, clientY: 400 })
    firePointer(svg, 'pointerup', { pointerId: 1, pointerType: 'mouse', clientX: 800, clientY: 400 })

    expect(transformLayer?.getAttribute('transform')).toContain('translate(150 40)')
    expect(screen.getByRole('button', { name: 'Select TRUCK-04' })).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByRole('complementary', { name: 'TRUCK-04' })).toBeInTheDocument()
  })

  it('supports two-pointer pinch zoom around its gesture center', () => {
    render(<TerminalMap />)
    const svg = getSvg()
    giveSvgSize(svg)

    firePointer(svg, 'pointerdown', { pointerId: 1, pointerType: 'touch', clientX: 400, clientY: 300 })
    firePointer(svg, 'pointerdown', { pointerId: 2, pointerType: 'touch', clientX: 800, clientY: 400 })
    firePointer(svg, 'pointermove', { pointerId: 2, pointerType: 'touch', clientX: 900, clientY: 450 })

    expect(Number.parseFloat(screen.getByLabelText('Current zoom level').textContent ?? '0')).toBeGreaterThan(100)
    expect(getSvg().querySelector('g[clip-path] > g')?.getAttribute('transform')).toContain('scale(')
  })

  it('does not select equipment after a drag that starts on the equipment control', () => {
    render(<TerminalMap />)
    const svg = getSvg()
    const crane = screen.getByRole('button', { name: 'Select CRANE-02' })
    firePointer(crane, 'pointerdown', { pointerId: 3, pointerType: 'mouse', button: 0, clientX: 100, clientY: 100 })
    firePointer(svg, 'pointermove', { pointerId: 3, pointerType: 'mouse', clientX: 180, clientY: 150 })
    firePointer(svg, 'pointerup', { pointerId: 3, pointerType: 'mouse', clientX: 180, clientY: 150 })
    fireEvent.click(crane)

    expect(crane).toHaveAttribute('aria-pressed', 'false')
    expect(screen.queryByRole('complementary')).not.toBeInTheDocument()
  })

  it('keeps keyboard and responsive viewport controls accessible alongside schematic map layers', async () => {
    const user = userEvent.setup()
    render(<TerminalMap />)
    const controls = screen.getByLabelText('Terminal map viewport controls')
    expect(controls).toBeInTheDocument()
    expect(controls).toHaveClass('flex-wrap')
    for (const name of ['Zoom in', 'Zoom out', 'Reset view']) {
      expect(screen.getByRole('button', { name })).toHaveClass('focus-visible:outline-2')
      expect(screen.getByRole('button', { name })).toHaveClass('min-h-11')
    }

    screen.getByRole('button', { name: 'Zoom in' }).focus()
    await user.keyboard('{Enter}')
    expect(screen.getByLabelText('Current zoom level')).toHaveTextContent('125%')
    expect(screen.getByText(/drag to pan · pinch to zoom/i)).toBeInTheDocument()
    expect(svgHasGeometry()).toBe(true)
  })
})

function svgHasGeometry() {
  const svg = getSvg()
  return svg.querySelectorAll('[data-crane-id]').length === 4
    && svg.querySelectorAll('[data-truck-id]').length === 16
    && svg.getAttribute('viewBox') === '0 0 1200 720'
}
