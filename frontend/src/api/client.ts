import { setSource } from './connection'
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

function isErrorBody(x: unknown): x is ApiErrorBody {
  return typeof x === 'object' && x !== null && typeof (x as ApiErrorBody).error === 'string'
}

/**
 * One request to the backend. If the API is unreachable (network error, or a 5xx with no
 * JSON error body, e.g. nginx with no upstream) it falls back to the typed mock backend and
 * marks the data source as `mock` so the UI can label it. Real API errors are thrown as ApiError.
 */
export async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  if (FORCE_MOCKS) return fromMock<T>(method, path, body)

  let res: Response
  try {
    res = await fetch(`${API_BASE}${path}`, {
      method,
      headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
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
