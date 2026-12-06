import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { getAccessToken, clearAccessToken, setAccessToken } from '../api/tokenStore'
import { TerminalMap } from '../components/terminal/TerminalMap'
import type { ResourceSnapshot } from '../components/terminal/resourceMapping'
import type { Page, PortResource } from '../types/api'
import { buildResourceStateWebSocketUrl, useResourceStateStream } from './useResourceStateStream'

class FakeWebSocket {
  static instances: FakeWebSocket[] = []
  onopen: ((event: Event) => void) | null = null
  onmessage: ((event: MessageEvent) => void) | null = null
  onerror: ((event: Event) => void) | null = null
  onclose: ((event: CloseEvent) => void) | null = null
  sent: string[] = []
  closeCalls: Array<{ code: number; reason: string }> = []

  constructor(readonly url: string) {
    FakeWebSocket.instances.push(this)
    queueMicrotask(() => this.onopen?.(new Event('open')))
  }

  send(message: string) {
    this.sent.push(message)
  }

  close(code = 1000, reason = '') {
    this.closeCalls.push({ code, reason })
  }

  serverSend(value: unknown) {
    this.onmessage?.({ data: typeof value === 'string' ? value : JSON.stringify(value) } as MessageEvent)
  }

  serverClose(code = 1006) {
    this.onclose?.({ code } as CloseEvent)
  }
}

function resource(overrides: Partial<PortResource> = {}): PortResource {
  return {
    id: 'T01', type: 'TRUCK', status: 'AVAILABLE', health_pct: '88.5', fuel_pct: '50',
    position: { zone: 'yard-a' }, version: 3, ...overrides,
  }
}

function page(item = resource(), others: PortResource[] = []): Page<PortResource> {
  return { items: [item, ...others], page: 1, page_size: 100, total: 1 + others.length }
}

function snapshot(data: Page<PortResource> | null, options: Partial<ResourceSnapshot> = {}): ResourceSnapshot {
  return { data, loading: false, error: null, refetch: vi.fn(), ...options }
}

function event(overrides: Record<string, unknown> = {}) {
  return {
    type: 'resource.updated',
    schema_version: 1,
    event_id: '7a3bc300-6e6b-43c2-8b80-7abc22d17e10',
    ts: new Date().toISOString(),
    data: {
      resource_id: 'T01',
      resource_type: 'TRUCK',
      version: 3,
      state: { fuel_pct: 72.5 },
    },
    ...overrides,
  }
}

function StreamHarness({ resourceSnapshot, showMap = false }: { resourceSnapshot: ResourceSnapshot; showMap?: boolean }) {
  const stream = useResourceStateStream(resourceSnapshot)
  return (
    <>
      <output data-testid="stream-status">{stream.status}</output>
      <output data-testid="resource-values">{JSON.stringify(stream.snapshot.data?.items)}</output>
      {showMap && <TerminalMap resourceSnapshot={stream.snapshot} resourceConnectionStatus={stream.status} />}
    </>
  )
}

async function connectFirstSocket() {
  await waitFor(() => expect(FakeWebSocket.instances).toHaveLength(1))
  const socket = FakeWebSocket.instances[0]
  await waitFor(() => expect(socket.sent).toHaveLength(1))
  expect(JSON.parse(socket.sent[0])).toEqual({ type: 'authenticate', access_token: 'stream-test-token' })
  expect(new URL(socket.url).search).toBe('')
  socket.serverSend({ type: 'connection.ready', schema_version: 1 })
  return socket
}

describe('resource-state WebSocket integration', () => {
  beforeEach(() => {
    FakeWebSocket.instances = []
    clearAccessToken()
    setAccessToken('stream-test-token')
    vi.stubGlobal('WebSocket', FakeWebSocket)
  })

  afterEach(() => {
    cleanup()
    clearAccessToken()
    vi.unstubAllGlobals()
    vi.unstubAllEnvs()
    vi.restoreAllMocks()
  })

  it('builds same-origin and configured API WebSocket URLs without query credentials', () => {
    expect(buildResourceStateWebSocketUrl('/api', 'https://port-sync-three.vercel.app/jobs'))
      .toBe('wss://port-sync-three.vercel.app/api/ws/resource-state')
    expect(buildResourceStateWebSocketUrl('https://api.example.test/api', 'http://localhost/'))
      .toBe('wss://api.example.test/api/ws/resource-state')
  })

  it('uses authenticated direct WSS independently of the Vercel REST rewrite', async () => {
    const direct = 'wss://portsync-i193.onrender.com/api/ws/resource-state'
    vi.stubEnv('VITE_RESOURCE_WS_URL', direct)
    render(<StreamHarness resourceSnapshot={snapshot(page())} />)
    const socket = await connectFirstSocket()
    expect(socket.url).toBe(direct)
    for (const invalid of [direct.replace('wss:', 'ws:'), direct + '?token=no', direct + '/other']) {
      vi.stubEnv('VITE_RESOURCE_WS_URL', invalid)
      expect(() => buildResourceStateWebSocketUrl()).toThrow()
    }
  })

  it('refreshes evaluator records through REST without opening a production socket', async () => {
    vi.stubEnv('VITE_RESOURCE_WS_URL', 'wss://account.example.test/api/ws/resource-state')
    setAccessToken('demo-test-token', true)
    const data = snapshot(page())
    render(<StreamHarness resourceSnapshot={data} showMap />)
    expect(await screen.findByText('Resource events: Snapshot only')).toBeInTheDocument()
    expect(screen.getByText(/mapped to synthetic resource records/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Select TRUCK-01' }))
    expect(screen.getByText(/belongs to the synthetic academic fixture/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Refresh map resource snapshot' }))
    expect(data.refetch).toHaveBeenCalledOnce()
    expect(FakeWebSocket.instances).toHaveLength(0)
  })

  it('authenticates with the stored bearer token in the first frame and becomes live after REST load', async () => {
    const refetch = vi.fn()
    const { rerender } = render(<StreamHarness resourceSnapshot={snapshot(null, { loading: true, refetch })} />)
    const socket = await connectFirstSocket()

    expect(screen.getByTestId('stream-status')).toHaveTextContent('connecting')
    expect(refetch).not.toHaveBeenCalled()
    rerender(<StreamHarness resourceSnapshot={snapshot(page(), { refetch })} />)
    await waitFor(() => expect(screen.getByTestId('stream-status')).toHaveTextContent('live'))
    expect(getAccessToken()).toBe('stream-test-token')
    expect(socket.url).not.toContain('stream-test-token')
  })

  it('merges partial event fields into only the mapped resource and synchronizes the drawer', async () => {
    render(<StreamHarness resourceSnapshot={snapshot(page(resource(), [resource({
      id: 'C1', type: 'CRANE', status: 'FAULT', fuel_pct: '30',
    })]))} showMap />)
    const socket = await connectFirstSocket()
    await waitFor(() => expect(screen.getByTestId('stream-status')).toHaveTextContent('live'))
    expect(screen.getByText('Resource events: Live')).toBeInTheDocument()

    const selectTruck = screen.getByRole('button', { name: 'Select TRUCK-01' })
    fireEvent.click(selectTruck)
    socket.serverSend(event())

    await waitFor(() => expect(screen.getByTestId('resource-values')).toHaveTextContent('"fuel_pct":"72.5"'))
    const drawer = screen.getByRole('complementary', { name: 'TRUCK-01' })
    expect(drawer).toHaveTextContent('72.5%')
    expect(drawer).toHaveTextContent('88.5%')
    expect(drawer).toHaveTextContent('AVAILABLE')
    expect(drawer).toHaveTextContent('Resource version')
    const resources = JSON.parse(screen.getByTestId('resource-values').textContent ?? '[]') as PortResource[]
    expect(resources.find((item) => item.id === 'C1')).toMatchObject({ fuel_pct: '30', status: 'FAULT' })
  })

  it('ignores duplicate IDs, outdated versions, and malformed or unsupported events', async () => {
    render(<StreamHarness resourceSnapshot={snapshot(page())} />)
    const socket = await connectFirstSocket()
    await waitFor(() => expect(screen.getByTestId('stream-status')).toHaveTextContent('live'))
    socket.serverSend(event({ ts: '2026-11-30T10:00:00Z' }))
    await waitFor(() => expect(screen.getByTestId('resource-values')).toHaveTextContent('"fuel_pct":"72.5"'))

    socket.serverSend(event({ data: { resource_id: 'T01', resource_type: 'TRUCK', version: 3, state: { fuel_pct: 81 } } }))
    socket.serverSend(event({
      event_id: '1bf0f1a0-8df4-45ab-9e8d-f4490fc79eac',
      ts: '2026-11-30T10:00:01Z',
      data: { resource_id: 'T01', resource_type: 'TRUCK', version: 3, state: { fuel_pct: 79 } },
    }))
    socket.serverSend(event({ event_id: '2bf0f1a0-8df4-45ab-9e8d-f4490fc79eac', ts: '2026-11-30T10:00:02Z', data: { resource_id: 'T01', resource_type: 'TRUCK', version: 2, state: { fuel_pct: 12 } } }))
    socket.serverSend(event({ schema_version: 2 }))
    socket.serverSend('{not-json')
    socket.serverSend(event({ data: { resource_id: 'T01', resource_type: 'CRANE', version: 4, state: { fuel_pct: 9 } } }))
    await act(async () => {})

    expect(screen.getByTestId('resource-values')).toHaveTextContent('"fuel_pct":"79"')
    expect(screen.getByTestId('resource-values')).toHaveTextContent('"health_pct":"88.5"')
    expect(screen.getByTestId('resource-values')).toHaveTextContent('"position":{"zone":"yard-a"}')
  })

  it('resynchronizes from REST after reconnect before applying buffered events', async () => {
    const refetch = vi.fn()
    const original = snapshot(page(), { refetch })
    const { rerender, unmount } = render(<StreamHarness resourceSnapshot={original} />)
    const first = await connectFirstSocket()
    await waitFor(() => expect(screen.getByTestId('stream-status')).toHaveTextContent('live'))

    act(() => first.serverClose(1006))
    await waitFor(() => expect(screen.getByTestId('stream-status')).toHaveTextContent('reconnecting'))
    await waitFor(() => expect(FakeWebSocket.instances).toHaveLength(2), { timeout: 2500 })
    const second = FakeWebSocket.instances[1]
    await waitFor(() => expect(second.sent).toHaveLength(1))
    second.serverSend({ type: 'connection.ready', schema_version: 1 })
    expect(refetch).toHaveBeenCalledOnce()
    await waitFor(() => expect(screen.getByTestId('stream-status')).toHaveTextContent('reconnecting'))

    rerender(<StreamHarness resourceSnapshot={snapshot(page(), { loading: true, refetch })} />)
    second.serverSend(event({ event_id: '50000000-0000-4000-8000-000000000001', ts: new Date(Date.now() + 1000).toISOString(), data: { resource_id: 'T01', resource_type: 'TRUCK', version: 4, state: { fuel_pct: 81 } } }))
    rerender(<StreamHarness resourceSnapshot={snapshot(page(resource({ fuel_pct: '75', version: 3 })), { refetch })} />)

    await waitFor(() => expect(screen.getByTestId('stream-status')).toHaveTextContent('live'))
    expect(screen.getByTestId('resource-values')).toHaveTextContent('"fuel_pct":"81"')
    unmount()
  })

  it('marks the stream reconnecting on a server notice and resynchronizes when ready returns', async () => {
    const refetch = vi.fn()
    const { rerender } = render(<StreamHarness resourceSnapshot={snapshot(page(), { refetch })} />)
    const socket = await connectFirstSocket()
    await waitFor(() => expect(screen.getByTestId('stream-status')).toHaveTextContent('live'))

    act(() => socket.serverSend({ type: 'connection.reconnecting', schema_version: 1 }))
    await waitFor(() => expect(screen.getByTestId('stream-status')).toHaveTextContent('reconnecting'))
    expect(refetch).not.toHaveBeenCalled()

    act(() => socket.serverSend({ type: 'connection.ready', schema_version: 1 }))
    expect(refetch).toHaveBeenCalledOnce()
    rerender(<StreamHarness resourceSnapshot={snapshot(page(), { loading: true, refetch })} />)
    rerender(<StreamHarness resourceSnapshot={snapshot(page(resource({ fuel_pct: '39' })), { refetch })} />)
    await waitFor(() => expect(screen.getByTestId('stream-status')).toHaveTextContent('live'))
    expect(screen.getByTestId('resource-values')).toHaveTextContent('"fuel_pct":"39"')
  })

  it('preserves manual refresh and buffers events until that REST refresh finishes', async () => {
    const refetch = vi.fn()
    const { rerender } = render(<StreamHarness resourceSnapshot={snapshot(page(), { refetch })} showMap />)
    const socket = await connectFirstSocket()
    await waitFor(() => expect(screen.getByTestId('stream-status')).toHaveTextContent('live'))

    fireEvent.click(screen.getByRole('button', { name: 'Refresh map resource snapshot' }))
    expect(refetch).toHaveBeenCalledOnce()
    rerender(<StreamHarness resourceSnapshot={snapshot(page(), { loading: true, refetch })} showMap />)
    socket.serverSend(event({ event_id: '60000000-0000-4000-8000-000000000001', ts: new Date(Date.now() + 1000).toISOString(), data: { resource_id: 'T01', resource_type: 'TRUCK', version: 4, state: { fuel_pct: 83 } } }))
    rerender(<StreamHarness resourceSnapshot={snapshot(page(resource({ fuel_pct: '70' })), { refetch })} showMap />)

    await waitFor(() => expect(screen.getByTestId('stream-status')).toHaveTextContent('live'))
    expect(screen.getByTestId('resource-values')).toHaveTextContent('"fuel_pct":"83"')
  })

  it('stops after authentication failure, clears the invalid session, and does not reconnect', async () => {
    render(<StreamHarness resourceSnapshot={snapshot(page())} />)
    const socket = await connectFirstSocket()
    act(() => socket.serverClose(4401))

    await waitFor(() => expect(screen.getByTestId('stream-status')).toHaveTextContent('disconnected'))
    expect(getAccessToken()).toBeNull()
    expect(FakeWebSocket.instances).toHaveLength(1)
  })

  it('closes its connection on unmount and does not open another on rerender', async () => {
    const firstSnapshot = snapshot(page())
    const { rerender, unmount } = render(<StreamHarness resourceSnapshot={firstSnapshot} />)
    const socket = await connectFirstSocket()
    rerender(<StreamHarness resourceSnapshot={snapshot(page(resource({ status: 'OPERATING' })))} />)
    expect(FakeWebSocket.instances).toHaveLength(1)

    unmount()
    expect(socket.closeCalls).toEqual([{ code: 1000, reason: 'Digital twin unmounted' }])
    expect(socket.onmessage).toBeNull()
  })
})
