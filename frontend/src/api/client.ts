import type { ApiErrorDetails, ApiErrorEnvelope } from '../types/api'
import { clearAccessToken, getAccessToken, hasEvaluatorSession } from './tokenStore'

export const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || '/api').replace(/\/+$/, '')
const evaluatorBase = () => import.meta.env.VITE_EVALUATOR_API_BASE_URL?.replace(/\/+$/, '')
export const evaluatorAvailable = () => Boolean(evaluatorBase())
export const UNAUTHORIZED_EVENT = 'portsync:unauthorized'

export type HttpMethod = 'GET' | 'POST' | 'PATCH' | 'PUT' | 'DELETE'
export type ApiQuery = Record<string, string | number | boolean | null | undefined>

export interface ApiRequestOptions {
  method?: HttpMethod
  body?: unknown
  onResponseHeaders?: (headers: Headers) => void
  headers?: HeadersInit
  signal?: AbortSignal
  /** Optional per-request timeout. No timeout is imposed unless requested. */
  timeoutMs?: number
  /** Defaults to true. Set false only for backend routes that are public. */
  auth?: boolean
  audience?: 'account' | 'evaluator'
  query?: ApiQuery
}

export class ApiError extends Error {
  readonly status: number
  readonly code: string
  readonly details: ApiErrorDetails

  constructor(envelope: ApiErrorEnvelope, status: number) {
    super(envelope.message)
    this.name = 'ApiError'
    this.status = status
    this.code = envelope.code
    this.details = envelope.details
  }
}

export interface ApiValidationIssue {
  path: Array<string | number>
  message: string
  type?: string
}

/** Extracts FastAPI/Pydantic field errors without exposing raw request values. */
export function getValidationIssues(error: ApiError): ApiValidationIssue[] {
  const errors = error.details.errors
  if (!Array.isArray(errors)) return []
  return errors.flatMap((item): ApiValidationIssue[] => {
    if (!isRecord(item) || !Array.isArray(item.loc) || typeof item.msg !== 'string') return []
    const path = item.loc.filter((part): part is string | number => typeof part === 'string' || typeof part === 'number')
    return [{ path, message: item.msg, ...(typeof item.type === 'string' ? { type: item.type } : {}) }]
  })
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function normalizeDetails(value: unknown): ApiErrorDetails {
  return isRecord(value) ? value : value === undefined ? {} : { value }
}

function defaultErrorCode(status: number): string {
  switch (status) {
    case 400: return 'BAD_REQUEST'
    case 401: return 'UNAUTHENTICATED'
    case 403: return 'FORBIDDEN'
    case 404: return 'NOT_FOUND'
    case 409: return 'CONFLICT'
    case 422: return 'VALIDATION_ERROR'
    default: return status >= 500 ? 'SERVER_ERROR' : 'HTTP_ERROR'
  }
}

function errorFromResponse(payload: unknown, response: Response): ApiError {
  if (isRecord(payload)) {
    const code = typeof payload.code === 'string' ? payload.code : defaultErrorCode(response.status)
    const message = typeof payload.message === 'string'
      ? payload.message
      : typeof payload.detail === 'string'
        ? payload.detail
        : response.statusText || `Request failed with status ${response.status}`
    const details = normalizeDetails(payload.details ?? payload.detail)
    return new ApiError({ code, message, details }, response.status)
  }

  return new ApiError({
    code: defaultErrorCode(response.status),
    message: typeof payload === 'string' && payload ? payload : response.statusText || `Request failed with status ${response.status}`,
    details: {},
  }, response.status)
}

function buildUrl(base: string, path: string, query?: ApiQuery): string {
  const normalizedPath = path.startsWith('/') ? path : `/${path}`
  const url = `${base}${normalizedPath}`
  if (!query) return url
  const params = new URLSearchParams()
  for (const [key, value] of Object.entries(query)) {
    if (value !== undefined && value !== null) params.set(key, String(value))
  }
  const queryString = params.toString()
  return queryString ? `${url}?${queryString}` : url
}

async function readResponse(response: Response): Promise<unknown> {
  if (response.status === 204 || response.status === 205) return undefined
  const text = await response.text()
  if (!text) return undefined
  const contentType = response.headers.get('content-type') ?? ''
  if (contentType.includes('json')) {
    try {
      return JSON.parse(text) as unknown
    } catch {
      return text
    }
  }
  try {
    return JSON.parse(text) as unknown
  } catch {
    return text
  }
}

function emitUnauthorized(): void {
  if (typeof window !== 'undefined') {
    window.dispatchEvent(new window.Event(UNAUTHORIZED_EVENT))
  }
}

export async function apiRequest<T>(path: string, options: ApiRequestOptions = {}): Promise<T> {
  const { method = 'GET', body, headers: suppliedHeaders, signal, timeoutMs, auth = true, query } = options
  const headers = new Headers(suppliedHeaders)
  headers.set('Accept', 'application/json')

  if (body !== undefined) {
    headers.set('Content-Type', 'application/json')
  }

  const evaluator = (options.audience ?? (hasEvaluatorSession() ? 'evaluator' : 'account')) === 'evaluator'
  const base = evaluator ? evaluatorBase() : API_BASE_URL
  const token = auth ? getAccessToken() : null
  if (!base || (auth && evaluator !== hasEvaluatorSession())) {
    throw new ApiError({ code: 'API_UNAVAILABLE', message: 'The requested PortSync environment is unavailable.', details: {} }, 503)
  }
  if (auth) {
    if (!token) {
      throw new ApiError({
        code: 'UNAUTHENTICATED',
        message: 'Sign in is required to make this request',
        details: {},
      }, 401)
    }
    headers.set('Authorization', `Bearer ${token}`)
  }

  const controller = new AbortController()
  let timedOut = false
  let timeout: ReturnType<typeof setTimeout> | undefined
  const abortFromCaller = () => controller.abort(signal?.reason)

  if (signal?.aborted) {
    throw signal.reason ?? new DOMException('The request was aborted', 'AbortError')
  }
  signal?.addEventListener('abort', abortFromCaller, { once: true })
  if (timeoutMs !== undefined) {
    if (timeoutMs <= 0) {
      signal?.removeEventListener('abort', abortFromCaller)
      throw new RangeError('timeoutMs must be greater than zero')
    }
    timeout = setTimeout(() => {
      timedOut = true
      controller.abort()
    }, timeoutMs)
  }

  try {
    const response = await fetch(buildUrl(base, path, query), {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: controller.signal,
    })
    const payload = await readResponse(response)
    if (!response.ok) {
      const error = errorFromResponse(payload, response)
      if (response.status === 401 && token && token === getAccessToken()) {
        clearAccessToken()
        emitUnauthorized()
      }
      throw error
    }
    options.onResponseHeaders?.(response.headers)
    return payload as T
  } catch (error) {
    if (error instanceof ApiError) throw error
    if (signal?.aborted) throw error
    if (timedOut) {
      throw new ApiError({ code: 'TIMEOUT', message: 'The API request timed out', details: {} }, 0)
    }
    throw new ApiError({
      code: 'NETWORK_ERROR',
      message: 'Could not reach the PortSync API',
      details: {},
    }, 0)
  } finally {
    if (timeout !== undefined) clearTimeout(timeout)
    signal?.removeEventListener('abort', abortFromCaller)
  }
}
