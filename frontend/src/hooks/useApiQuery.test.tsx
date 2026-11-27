import { act, renderHook, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { ApiError } from '../api/client'
import { useApiQuery } from './useApiQuery'

describe('useApiQuery', () => {
  it('exposes loading, success data, and a refetch action', async () => {
    const load = vi.fn(async (_signal: AbortSignal) => 'ready')
    const { result } = renderHook(() => useApiQuery(load))

    expect(result.current.loading).toBe(true)
    await waitFor(() => expect(result.current.data).toBe('ready'))
    expect(result.current.loading).toBe(false)
    expect(result.current.error).toBeNull()

    act(() => result.current.refetch())
    await waitFor(() => expect(load).toHaveBeenCalledTimes(2))
  })

  it('exposes API failures to the caller', async () => {
    const failure = new ApiError({ code: 'CONFLICT', message: 'Stale record', details: {} }, 409)
    const load = vi.fn(async (_signal: AbortSignal): Promise<string> => { throw failure })
    const { result } = renderHook(() => useApiQuery(load))

    await waitFor(() => expect(result.current.error).toBe(failure))
    expect(result.current.loading).toBe(false)
  })

  it('aborts an in-flight request when the hook unmounts', () => {
    let requestSignal: AbortSignal | undefined
    const load = vi.fn((signal: AbortSignal) => {
      requestSignal = signal
      return new Promise<string>(() => undefined)
    })
    const { unmount } = renderHook(() => useApiQuery(load))

    unmount()
    expect(requestSignal?.aborted).toBe(true)
  })
})
