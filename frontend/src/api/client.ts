import { setSource, simulated } from './connection'
import type { ApiErrorBody } from './types'
import { mockFetch } from '@/mocks/server'

export const API_BASE = (import.meta.env.VITE_API_BASE as string | undefined) ?? 'http://localhost:8001/api'
const FORCE_MOCKS = import.meta.env.VITE_USE_MOCKS === 'true'

export class ApiError extends Error {
  status: number
  code: string
  detail: unknown
  constructor(status: number, body: ApiErrorBody) {
    super(body.message)
    this.status = status
    this.code = body.error
    this.detail = body.detail
  }
}

/** Who is calling: sent as x-actor / x-role (PUT /config/slo and /autonomy read x-actor). */
const identity = { actor: 'operator', role: '' }
export function setRequestIdentity(actor: string, role: string) {
  identity.actor = actor
  identity.role = role
}

function isErrorBody(x: unknown): x is ApiErrorBody {
  return typeof x === 'object' && x !== null && typeof (x as ApiErrorBody).error === 'string'
}

/**
 * One request to the backend. If the API is unreachable (network error, or a 5xx with no
 * JSON error body, e.g. nginx with no upstream) it falls back to the typed mock backend and
 * marks the data source as `mock` so the UI can label it. Real API errors are thrown as ApiError.
 */
export async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  if (FORCE_MOCKS || simulated()) return fromMock<T>(method, path, body)

  let res: Response
  try {
    res = await fetch(`${API_BASE}${path}`, {
      method,
      headers: {
        ...(body === undefined ? {} : { 'Content-Type': 'application/json' }),
        'x-actor': identity.actor,
        ...(identity.role ? { 'x-role': identity.role } : {}),
      },
      body: body === undefined ? undefined : JSON.stringify(body),
    })
  } catch {
    return fromMock<T>(method, path, body)
  }

  const text = await res.text()
  let json: unknown = undefined
  try {
    json = text ? JSON.parse(text) : undefined
  } catch {
    json = undefined
  }

  if (!res.ok) {
    if (res.status >= 500 && !isErrorBody(json)) return fromMock<T>(method, path, body)
    setSource('api')
    // FastAPI's own 404 for a route that does not exist yet: say so instead of a bare "Not Found".
    if (res.status === 404 && (json as { detail?: unknown } | undefined)?.detail === 'Not Found')
      throw new ApiError(404, { error: 'NOT_IMPLEMENTED', message: `${method} ${path.split('?')[0]} is not on the backend yet`, detail: 'the command endpoints arrive with T2-S2' })
    if (res.status === 422 && !isErrorBody(json))
      throw new ApiError(422, { error: 'VALIDATION_ERROR', message: 'Request body rejected', detail: (json as { detail?: unknown } | undefined)?.detail })
    throw new ApiError(
      res.status,
      isErrorBody(json) ? json : { error: `HTTP_${res.status}`, message: res.statusText || 'Request failed' },
    )
  }
  setSource('api')
  return json as T
}

async function fromMock<T>(method: string, path: string, body?: unknown): Promise<T> {
  setSource('mock')
  const { status, json } = await mockFetch(method, path, body)
  if (status >= 400) throw new ApiError(status, json as ApiErrorBody)
  return json as T
}

export const api = {
  get: <T>(path: string) => request<T>('GET', path),
  post: <T>(path: string, body?: unknown) => request<T>('POST', path, body ?? {}),
  put: <T>(path: string, body: unknown) => request<T>('PUT', path, body),
  patch: <T>(path: string, body: unknown) => request<T>('PATCH', path, body),
}
