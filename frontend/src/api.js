/**
 * Requests to the scanner's API. Sign-in lives in httpOnly cookies the page never sees: a
 * short-lived access token, renewed with the refresh token when the server answers 401.
 */
export class ApiError extends Error {
  constructor(status, message) {
    super(message)
    this.status = status
  }
}

const SIGNED_OUT = 'plate-scanner:signed-out'
let refreshing = null

/** Renew the access token. Concurrent callers share one request. Resolves true on success. */
export function refreshSession() {
  refreshing ??= fetch('/api/auth/refresh', { method: 'POST', credentials: 'same-origin' })
    .then((response) => response.ok, () => false)
    .finally(() => setTimeout(() => (refreshing = null)))
  return refreshing
}

/** Run when the session ends and cannot be renewed (expired, signed out elsewhere, password changed). */
export function onSignedOut(listener) {
  addEventListener(SIGNED_OUT, listener)
  return () => removeEventListener(SIGNED_OUT, listener)
}

/** fetch with sign-in: renews the session once on 401. json: a body to send as JSON. */
export async function api(url, { json, headers, ...options } = {}) {
  const init = { credentials: 'same-origin', ...options, headers: { ...headers } }
  if (json !== undefined) {
    init.body = JSON.stringify(json)
    init.headers['content-type'] = 'application/json'
  }
  let response = await fetch(url, init)
  if (response.status === 401 && !url.startsWith('/api/auth/')) {
    if (await refreshSession()) response = await fetch(url, init)
    if (response.status === 401) dispatchEvent(new Event(SIGNED_OUT))
  }
  return response
}

function message(detail, status) {
  if (typeof detail === 'string') return detail
  // Request validation errors: a list of {msg}
  if (Array.isArray(detail)) return detail.map((d) => d.msg).join(' ')
  return status === 503 ? 'The server is not ready.' : `Something went wrong (${status}).`
}

/** api() for JSON replies; throws ApiError with the server's message on failure. */
export async function apiJson(url, options) {
  let response
  try {
    response = await api(url, options)
  } catch {
    throw new ApiError(0, "Can't reach the scanner. Check that server.py is running.")
  }
  const body = await response.json().catch(() => ({}))
  if (!response.ok) throw new ApiError(response.status, message(body.detail, response.status))
  return body
}
