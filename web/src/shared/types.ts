/**
 * The API contract, defined once as runtime schemas with the static types derived
 * from them. Nothing hand-writes an interface that could drift from what the
 * server actually sends.
 *
 * The Python side is the producer of these shapes; this file is the consumer's
 * statement of what it will accept. Validation happens at the boundary, in
 * `api.ts`, so a shape change shows up as a clear error at the fetch site rather
 * than as `undefined` deep inside a chart.
 */
import { z } from 'zod'

export const PointSchema = z.object({
  windowEnd: z.string(),
  nTicks: z.number(),
  avgMid: z.number(),
  minMid: z.number(),
  maxMid: z.number(),
  stddevMid: z.number(),
  avgSpread: z.number(),
  lastMid: z.number(),
  zScore: z.number(),
  peakZ: z.number(),
})

export const SeriesSchema = z.object({
  symbol: z.string(),
  points: z.array(PointSchema),
  flaggedAt: z.array(z.string()),
})

export const PipelineConfigSchema = z.object({
  windowSeconds: z.number(),
  emitSeconds: z.number(),
  zThreshold: z.number(),
  minSamples: z.number(),
  pollSeconds: z.number(),
})

export const MetricsResponseSchema = z.object({
  series: z.array(SeriesSchema),
  totalWindows: z.number(),
  firstWindow: z.string().nullable(),
  lastWindow: z.string().nullable(),
  config: PipelineConfigSchema,
})

export const AnomalySchema = z.object({
  detectedAt: z.string(),
  symbol: z.string(),
  lastMid: z.number(),
  avgMid: z.number(),
  stddevMid: z.number(),
  peakZ: z.number(),
  reason: z.string(),
  kind: z.string(),
})

export const AnomaliesResponseSchema = z.object({
  total: z.number(),
  items: z.array(AnomalySchema),
  bySymbol: z.array(
    z.object({
      symbol: z.string(),
      count: z.number(),
      worstZ: z.number(),
      lastAt: z.string().nullable(),
    }),
  ),
})

export const IncidentSchema = z.object({
  symbol: z.string(),
  kind: z.string(),
  flags: z.number(),
  worstZ: z.number(),
  startedAt: z.string(),
  endedAt: z.string(),
})

export const IncidentsResponseSchema = z.object({
  incidents: z.array(IncidentSchema),
  collapsedFrom: z.number(),
})

export const HealthSchema = z.object({
  broker: z.object({
    up: z.boolean(),
    topic: z.string().optional(),
    partitions: z.number().optional(),
    error: z.string().optional(),
  }),
  storage: z.object({
    up: z.boolean(),
    rows: z.number().optional(),
    lastWindow: z.string().nullable().optional(),
    error: z.string().optional(),
  }),
})

/** Every stage can fail on its own, so every stage may carry an error instead. */
const stage = <T extends z.ZodTypeAny>(shape: T) =>
  z.union([shape, z.object({ error: z.string() })])

export const TraceResponseSchema = z.object({
  symbol: z.string(),
  stages: z.object({
    api: stage(z.object({ url: z.string(), body: z.unknown(), shape: z.string() })),
    event: stage(
      z.object({
        topic: z.string(),
        partition: z.number(),
        offset: z.number(),
        timestampMs: z.number(),
        key: z.string().nullable(),
        value: z.unknown(),
        valueBytes: z.number(),
        shape: z.string(),
      }),
    ),
    window: stage(
      z.object({
        heldCount: z.number(),
        heldSample: z.array(
          z.object({ t: z.number(), mid: z.number(), spread: z.number() }),
        ),
        stats: z.object({
          n: z.number(),
          avgMid: z.number(),
          minMid: z.number(),
          maxMid: z.number(),
          stddevMid: z.number(),
          avgSpread: z.number(),
          lastMid: z.number(),
        }),
        zScore: z.number(),
        peakZ: z.number(),
        threshold: z.number(),
        verdict: z.string(),
        shape: z.string(),
      }),
    ),
    storage: stage(
      z.object({
        metricCols: z.array(z.string()),
        metricRow: z.array(z.string()),
        anomalyCols: z.array(z.string()),
        anomalyRow: z.array(z.string()),
        rollupSql: z.string(),
        rollupCols: z.array(z.string()),
        rollupRows: z.array(z.array(z.string())),
        shape: z.string(),
      }),
    ),
  }),
})

export type Point = z.infer<typeof PointSchema>
export type Series = z.infer<typeof SeriesSchema>
export type MetricsResponse = z.infer<typeof MetricsResponseSchema>
export type Anomaly = z.infer<typeof AnomalySchema>
export type AnomaliesResponse = z.infer<typeof AnomaliesResponseSchema>
export type Incident = z.infer<typeof IncidentSchema>
export type IncidentsResponse = z.infer<typeof IncidentsResponseSchema>
export type Health = z.infer<typeof HealthSchema>
export type TraceResponse = z.infer<typeof TraceResponseSchema>

export const hasError = <T,>(v: T | { error: string }): v is { error: string } =>
  typeof v === 'object' && v !== null && 'error' in v
