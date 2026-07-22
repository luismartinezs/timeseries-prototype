/**
 * Mechanical infrastructure for talking to the Python API. No business logic.
 *
 * Every response is validated against its schema at the boundary, so a drift
 * between the Python shape and the TypeScript expectation surfaces here with a
 * readable message instead of as a broken chart three components deep.
 */
import type { z } from 'zod'
import {
  AnomaliesResponseSchema,
  HealthSchema,
  IncidentsResponseSchema,
  MetricsResponseSchema,
  TraceResponseSchema,
} from './types'

const BASE = import.meta.env.PUBLIC_API_URL ?? 'http://127.0.0.1:8787'

export class ApiError extends Error {
  constructor(message: string, readonly status?: number) {
    super(message)
    this.name = 'ApiError'
  }
}

async function get<T extends z.ZodTypeAny>(
  path: string,
  schema: T,
  signal?: AbortSignal,
): Promise<z.infer<T>> {
  let res: Response
  try {
    res = await fetch(`${BASE}${path}`, { signal })
  } catch (cause) {
    if ((cause as Error).name === 'AbortError') throw cause
    throw new ApiError(
      `Cannot reach the API at ${BASE}. Is it running? Try \`make api\`.`,
    )
  }

  if (!res.ok) {
    const body = await res.json().catch(() => ({}) as Record<string, unknown>)
    throw new ApiError(
      typeof body.error === 'string' ? body.error : `${res.status} from ${path}`,
      res.status,
    )
  }

  const parsed = schema.safeParse(await res.json())
  if (!parsed.success) {
    throw new ApiError(`Unexpected shape from ${path}: ${parsed.error.issues[0]?.message}`)
  }
  return parsed.data
}

export const fetchMetrics = (limit = 240, signal?: AbortSignal) =>
  get(`/api/metrics?limit=${limit}`, MetricsResponseSchema, signal)

export const fetchAnomalies = (limit = 50, signal?: AbortSignal) =>
  get(`/api/anomalies?limit=${limit}`, AnomaliesResponseSchema, signal)

export const fetchIncidents = (signal?: AbortSignal) =>
  get('/api/anomalies/incidents', IncidentsResponseSchema, signal)

export const fetchHealth = (signal?: AbortSignal) =>
  get('/api/pipeline/health', HealthSchema, signal)

export const fetchTrace = (symbol: string, signal?: AbortSignal) =>
  get(`/api/pipeline/trace?symbol=${encodeURIComponent(symbol)}`, TraceResponseSchema, signal)

/** Shared formatters, so every component renders a price the same way. */
export const fmtPrice = (v: number) =>
  v >= 10
    ? v.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })
    : v.toLocaleString(undefined, { minimumFractionDigits: 4, maximumFractionDigits: 4 })

export const fmtTime = (iso: string) =>
  new Date(iso).toLocaleTimeString(undefined, { hour12: false })

export const fmtZ = (v: number) => `${v >= 0 ? '+' : ''}${v.toFixed(2)}σ`
