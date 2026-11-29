import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'
import { TerminalMap } from './TerminalMap'

afterEach(cleanup)

describe('equipment detail drawer', () => {
  it('opens for a crane with its schematic berth and layout metadata', () => {
    render(<TerminalMap />)

    fireEvent.click(screen.getByRole('button', { name: 'Select CRANE-01' }))

    const drawer = screen.getByRole('complementary', { name: 'CRANE-01' })
    expect(within(drawer).getByText('Crane')).toBeInTheDocument()
    expect(within(drawer).getByText('BERTH-01')).toBeInTheDocument()
    expect(within(drawer).getByText('Schematic')).toBeInTheDocument()
    expect(within(drawer).getByText(/x 300, y 0 layout units \(not GPS\)/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Select CRANE-01' })).toHaveAttribute('aria-pressed', 'true')
  })

  it('opens for a truck with no berth assignment and labels operational data unavailable', () => {
    render(<TerminalMap />)

    fireEvent.click(screen.getByRole('button', { name: 'Select TRUCK-06' }))

    const drawer = screen.getByRole('complementary', { name: 'TRUCK-06' })
    expect(within(drawer).getByText('Terminal truck')).toBeInTheDocument()
    expect(within(drawer).queryByText(/BERTH-/)).not.toBeInTheDocument()
    expect(within(drawer).getByText('Not connected')).toBeInTheDocument()
    expect(within(drawer).getAllByText('Not available')).toHaveLength(4)
    expect(within(drawer).getByText(/x 435, y 367 layout units \(not GPS\)/)).toBeInTheDocument()
    expect(within(drawer).queryByText(/%|assignment|telemetry timestamp/i)).not.toBeInTheDocument()
  })

  it('updates the drawer when another equipment item is selected', () => {
    render(<TerminalMap />)
    fireEvent.click(screen.getByRole('button', { name: 'Select TRUCK-01' }))
    expect(screen.getByRole('complementary', { name: 'TRUCK-01' })).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Select CRANE-03' }))

    expect(screen.queryByRole('complementary', { name: 'TRUCK-01' })).not.toBeInTheDocument()
    const drawer = screen.getByRole('complementary', { name: 'CRANE-03' })
    expect(within(drawer).getByText('BERTH-03')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Select TRUCK-01' })).toHaveAttribute('aria-pressed', 'false')
    expect(screen.getByRole('button', { name: 'Select CRANE-03' })).toHaveAttribute('aria-pressed', 'true')
  })

  it('moves focus into the drawer and returns it to the invoking equipment after close', () => {
    render(<TerminalMap />)
    const truck = screen.getByRole('button', { name: 'Select TRUCK-08' })

    fireEvent.click(truck)

    const close = screen.getByRole('button', { name: 'Close equipment details' })
    expect(close).toHaveFocus()
    fireEvent.click(close)

    expect(screen.queryByRole('complementary', { name: 'TRUCK-08' })).not.toBeInTheDocument()
    expect(truck).toHaveAttribute('aria-pressed', 'false')
    expect(truck).toHaveFocus()
    expect(screen.getByRole('status')).toHaveTextContent('No crane or truck selected')
  })

  it('closes on Escape and restores focus to the selected crane', () => {
    render(<TerminalMap />)
    const crane = screen.getByRole('button', { name: 'Select CRANE-04' })
    fireEvent.click(crane)
    expect(screen.getByRole('button', { name: 'Close equipment details' })).toHaveFocus()

    fireEvent.keyDown(document, { key: 'Escape' })

    expect(screen.queryByRole('complementary', { name: 'CRANE-04' })).not.toBeInTheDocument()
    expect(crane).toHaveAttribute('aria-pressed', 'false')
    expect(crane).toHaveFocus()
  })

  it('provides an accessible description and a responsive, non-modal panel beside or below the map', () => {
    const { container } = render(<TerminalMap />)
    fireEvent.click(screen.getByRole('button', { name: 'Select CRANE-02' }))

    const drawer = screen.getByRole('complementary', { name: 'CRANE-02' })
    expect(drawer).toHaveAttribute('aria-describedby')
    expect(within(drawer).getByText(/separate from the fetched backend resource snapshot.*does not receive live telemetry/i)).toBeInTheDocument()
    expect(drawer).not.toHaveAttribute('aria-modal')
    expect(container.querySelector('.terminal-map-layout')).toHaveClass('xl:grid-cols-[minmax(0,1fr)_20rem]')
    expect(drawer).toHaveClass('min-w-0')
  })
})
