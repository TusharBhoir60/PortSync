import { useCallback, useEffect, useState, type DependencyList } from 'react'

export interface ApiQueryState<T> {
  data: T | null
  loading: boolean
  error: Error | null
  refetch: () => void
}

export type ApiLoader<T> = (signal: AbortSignal) => Promise<T>

/**
 * Runs a read request when its dependencies change and aborts the old request
 * on dependency changes or unmount. Keep `load` stable with useCallback.
 */
export function useApiQuery<T>(load: ApiLoader<T>, dependencies: DependencyList = []): ApiQueryState<T> {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState<Error | null>(null)
  const [loading, setLoading] = useState(true)
  const [requestVersion, setRequestVersion] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    let current = true
    setLoading(true)
    setError(null)

    load(controller.signal)
      .then((result) => {
        if (current) setData(result)
      })
      .catch((reason: unknown) => {
        if (!current || controller.signal.aborted) return
        setError(reason instanceof Error ? reason : new Error('The API request failed'))
      })
      .finally(() => {
        if (current) setLoading(false)
      })

    return () => {
      current = false
      controller.abort()
    }
    // Callers provide the values that define their query, and should memoize load.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [load, requestVersion, ...dependencies])

  const refetch = useCallback(() => setRequestVersion((version) => version + 1), [])
  return { data, loading, error, refetch }
}
