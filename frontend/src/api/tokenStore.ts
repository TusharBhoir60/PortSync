const ACCESS_TOKEN_KEY = 'portsync.access_token'
const EVALUATOR_TOKEN_KEY = 'portsync.evaluator_access_token'

export function hasEvaluatorSession(): boolean {
  try {
    return typeof window !== 'undefined' && window.sessionStorage.getItem(EVALUATOR_TOKEN_KEY) !== null
  } catch {
    return false
  }
}

export function getAccessToken(): string | null {
  if (typeof window === 'undefined') return null
  try {
    return window.sessionStorage.getItem(EVALUATOR_TOKEN_KEY) ?? window.sessionStorage.getItem(ACCESS_TOKEN_KEY)
  } catch {
    return null
  }
}

export function setAccessToken(token: string, evaluator = false): void {
  if (typeof window === 'undefined') return
  window.sessionStorage.setItem(evaluator ? EVALUATOR_TOKEN_KEY : ACCESS_TOKEN_KEY, token)
  window.sessionStorage.removeItem(evaluator ? ACCESS_TOKEN_KEY : EVALUATOR_TOKEN_KEY)
}

export function clearAccessToken(): void {
  if (typeof window === 'undefined') return
  try {
    window.sessionStorage.removeItem(ACCESS_TOKEN_KEY)
    window.sessionStorage.removeItem(EVALUATOR_TOKEN_KEY)
  } catch {
    // Local logout must remain safe if browser storage is unavailable.
  }
}
