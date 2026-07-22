<script setup lang="ts">
/**
 * Interactive island: one symbol's price trace and its z-score strip.
 *
 * SVG built from computed strings rather than a plotting library. The maths is
 * pure and lives in this file, which is the whole slice for "draw one symbol".
 */
import { computed } from 'vue'
import type { Series } from '../../shared/types'
import { fmtPrice, fmtZ } from '../../shared/api'

const props = defineProps<{ series: Series; threshold: number; windowSeconds: number }>()

const W = 900
const H = 190
const ZH = 90
const PAD = { l: 8, r: 8, t: 14, b: 18 }

const pts = computed(() => props.series.points)

const scaleX = (v: number, lo: number, hi: number) =>
  hi <= lo ? PAD.l : PAD.l + ((v - lo) / (hi - lo)) * (W - PAD.l - PAD.r)

const scaleY = (v: number, lo: number, hi: number, h: number) =>
  hi <= lo ? h / 2 : PAD.t + (1 - (v - lo) / (hi - lo)) * (h - PAD.t - PAD.b)

const times = computed(() => pts.value.map((p) => Date.parse(p.windowEnd)))

/**
 * Scale to the window averages, not to min/max. One injected spike sits several
 * percent away from everything else; letting it set the range squashes the real
 * movement into a flat line. The band is clipped instead, and the flag marks
 * still show where the excursions were.
 */
const bounds = computed(() => {
  const avgs = pts.value.map((p) => p.avgMid)
  if (!avgs.length) return { lo: 0, hi: 1 }
  const lo = Math.min(...avgs)
  const hi = Math.max(...avgs)
  const pad = (hi - lo) * 0.18 || Math.max(Math.abs(hi) * 0.0004, 0.01)
  return { lo: lo - pad, hi: hi + pad }
})

const xs = computed(() => {
  const t = times.value
  if (t.length < 2) return []
  const [t0, t1] = [t[0]!, t.at(-1)!]
  return t.map((v) => scaleX(v, t0, t1))
})

const linePoints = computed(() =>
  pts.value
    .map((p, i) => `${xs.value[i]!.toFixed(1)},${scaleY(p.avgMid, bounds.value.lo, bounds.value.hi, H).toFixed(1)}`)
    .join(' '),
)

const bandPoints = computed(() => {
  const { lo, hi } = bounds.value
  const top = pts.value.map((p, i) => `${xs.value[i]!.toFixed(1)},${scaleY(p.maxMid, lo, hi, H).toFixed(1)}`)
  const bottom = pts.value
    .map((p, i) => `${xs.value[i]!.toFixed(1)},${scaleY(p.minMid, lo, hi, H).toFixed(1)}`)
    .reverse()
  return [...top, ...bottom].join(' ')
})

const gridLines = computed(() => {
  const { lo, hi } = bounds.value
  return [0.25, 0.5, 0.75].map((f) => scaleY(lo + (hi - lo) * f, lo, hi, H))
})

const flagMarks = computed(() => {
  const t = times.value
  if (t.length < 2) return []
  const [t0, t1] = [t[0]!, t.at(-1)!]
  return props.series.flaggedAt
    .map((iso) => Date.parse(iso))
    .filter((v) => v >= t0 && v <= t1)
    .map((v) => scaleX(v, t0, t1))
})

const zBound = computed(() =>
  Math.max(3.5, Math.max(...pts.value.map((p) => Math.abs(p.peakZ)), 3.5) * 1.1),
)

const zLine = computed(() =>
  pts.value
    .map((p, i) => `${xs.value[i]!.toFixed(1)},${scaleY(p.peakZ, -zBound.value, zBound.value, ZH).toFixed(1)}`)
    .join(' '),
)

const zHits = computed(() =>
  pts.value
    .map((p, i) => ({ x: xs.value[i]!, y: scaleY(p.peakZ, -zBound.value, zBound.value, ZH), z: p.peakZ }))
    .filter((d) => Math.abs(d.z) >= props.threshold),
)

const zeroY = computed(() => scaleY(0, -zBound.value, zBound.value, ZH))
const hiY = computed(() => scaleY(props.threshold, -zBound.value, zBound.value, ZH))
const loY = computed(() => scaleY(-props.threshold, -zBound.value, zBound.value, ZH))

const endpoint = computed(() => {
  const last = pts.value.at(-1)
  if (!last || !xs.value.length) return null
  return { x: xs.value.at(-1)!, y: scaleY(last.avgMid, bounds.value.lo, bounds.value.hi, H) }
})

const latest = computed(() => pts.value.at(-1) ?? null)

const drift = computed(() => {
  const first = pts.value[0]?.avgMid
  const last = latest.value?.avgMid
  return first && last ? ((last - first) / first) * 100 : 0
})

const flagCount = computed(() => flagMarks.value.length)
const clipId = computed(() => `clip-${props.series.symbol.toLowerCase()}`)
</script>

<template>
  <section class="card panel">
    <header>
      <div class="ident">
        <h3>{{ series.symbol }}</h3>
        <p v-if="latest" class="price">
          {{ fmtPrice(latest.avgMid) }}
          <span class="qual">window avg</span>
          <span class="drift" :class="drift >= 0 ? 'up' : 'down'">
            {{ drift >= 0 ? '+' : '' }}{{ drift.toFixed(2) }}%
          </span>
        </p>
      </div>
      <div class="stats">
        <span>{{ pts.length }} windows</span>
        <span class="badge" :class="{ flag: flagCount > 0 }">{{ flagCount }} flagged</span>
      </div>
    </header>

    <div class="plot">
      <svg
        class="chart"
        :viewBox="`0 0 ${W} ${H}`"
        role="img"
        :aria-label="`${series.symbol} window average across ${pts.length} windows, ${flagCount} flagged as anomalous`"
      >
        <defs>
          <clipPath :id="clipId">
            <rect :x="PAD.l" :y="PAD.t" :width="W - PAD.l - PAD.r" :height="H - PAD.t - PAD.b" />
          </clipPath>
        </defs>
        <line
          v-for="(y, i) in gridLines"
          :key="`g${i}`"
          class="gridline"
          :x1="PAD.l"
          :y1="y"
          :x2="W - PAD.r"
          :y2="y"
        />
        <g :clip-path="`url(#${clipId})`">
          <polygon class="band" :points="bandPoints" />
          <polyline class="trace-line" :points="linePoints" />
        </g>
        <line
          v-for="(x, i) in flagMarks"
          :key="`f${i}`"
          class="trace-mark"
          :x1="x"
          :y1="PAD.t"
          :x2="x"
          :y2="H - PAD.b"
        />
        <template v-if="endpoint">
          <circle class="endpoint-halo" :cx="endpoint.x" :cy="endpoint.y" r="6" />
          <circle class="endpoint" :cx="endpoint.x" :cy="endpoint.y" r="2.6" />
        </template>
      </svg>
      <span class="tick hi">{{ fmtPrice(bounds.hi) }}</span>
      <span class="tick lo">{{ fmtPrice(bounds.lo) }}</span>
    </div>

    <p class="caption">
      The line is each window&rsquo;s average price; the shaded band spans the cheapest
      and dearest price seen inside it. Red uprights mark flagged windows. The scale
      follows the averages, so a large injected spike runs off the top rather than
      flattening everything else.
    </p>

    <div class="plot">
      <svg
        class="chart"
        :viewBox="`0 0 ${W} ${ZH}`"
        role="img"
        :aria-label="`${series.symbol} peak deviation per window, alert threshold ${threshold} sigma`"
      >
        <line class="axis" :x1="PAD.l" :y1="zeroY" :x2="W - PAD.r" :y2="zeroY" />
        <line class="thresh" :x1="PAD.l" :y1="hiY" :x2="W - PAD.r" :y2="hiY" />
        <line class="thresh" :x1="PAD.l" :y1="loY" :x2="W - PAD.r" :y2="loY" />
        <polyline class="trace-zline" :points="zLine" />
        <circle v-for="(d, i) in zHits" :key="`h${i}`" class="trace-hit" :cx="d.x" :cy="d.y" r="3" />
      </svg>
      <span class="tick alert-above">alert above {{ fmtZ(threshold) }}</span>
    </div>

    <p class="caption">
      How far the most extreme price in each window sat from that window&rsquo;s own
      average, counted in standard deviations. Dots crossed the threshold.
    </p>
  </section>
</template>

<style scoped>
.card {
  margin: 0 0 14px;
  overflow: hidden;
}

header {
  display: flex;
  flex-wrap: wrap;
  gap: 10px 20px;
  align-items: baseline;
  justify-content: space-between;
  padding: 16px 20px 14px;
  border-bottom: 1px solid var(--rule);
}

/* The card is about one price, so that price is the second-largest thing on the
   page after the flagged count, and the window tally that used to sit beside it
   at equal weight is now visibly a footnote. Ticker and price share a baseline
   because they are one label, read left to right. */
.ident {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 6px 14px;
}

.price {
  margin: 0;
  font: 600 var(--t-price)/1 var(--mono);
  letter-spacing: -0.03em;
  font-variant-numeric: tabular-nums;
}

/* The figure is the window average, not the spot price, and at this size it
   would be read as the spot price without saying so. Kept small and muted: the
   qualifier matters, the reader looking at the number does not need it shouted. */
.qual {
  font: var(--t-label)/1 var(--mono);
  font-weight: 500;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: var(--muted);
  margin-left: 4px;
}

.drift {
  font-size: var(--t-sm);
  font-weight: 500;
  letter-spacing: 0;
  margin-left: 2px;
}

.stats {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 14px;
  font: var(--t-sm)/1 var(--mono);
  color: var(--muted);
  font-variant-numeric: tabular-nums;
}

/* Filled rather than outlined, and only when the count is non-zero: a card with
   nothing flagged should carry no red at all, so the ones that do are findable
   by scanning down the column of headers rather than by reading each number. */
.badge {
  padding: 3px 9px;
  border-radius: 999px;
  /* The page ground, recessed against the card it sits on. An ink tint would do
     the same job by eye but lightens the panel in the dark theme, which walks
     the muted text on top of it down to 6.9:1. */
  background: var(--ground);
}

.badge.flag {
  color: var(--alert);
  font-weight: 600;
  background: color-mix(in oklab, var(--alert) 7%, transparent);
}

.plot {
  position: relative;
  padding: 14px 0 0;
}

.chart {
  width: 100%;
  height: auto;
  display: block;
  overflow: visible;
}

.caption {
  color: var(--muted);
  font-size: var(--t-sm);
  line-height: 1.5;
  margin: 6px 20px 14px;
  max-width: 72ch;
}

.band {
  fill: var(--band);
  stroke: none;
}

.trace-line {
  fill: none;
  stroke: var(--signal);
  stroke-width: 1.9;
  stroke-linejoin: round;
  stroke-linecap: round;
}

.trace-zline {
  fill: none;
  stroke: var(--signal);
  stroke-width: 1.4;
  stroke-linejoin: round;
}

.endpoint {
  fill: var(--signal);
}

.endpoint-halo {
  fill: var(--signal);
  opacity: 0.18;
}

.trace-mark {
  stroke: var(--alert);
  stroke-width: 1.4;
  /* These uprights mark flagged windows, so they carry meaning and SC 1.4.11
     applies: 0.32 alpha put them at 1.8:1 against the panel. 0.75 clears 3:1
     in both themes while still reading as a background marker. */
  opacity: 0.75;
}

.trace-hit {
  fill: var(--alert);
}

.gridline {
  stroke: var(--grid);
  stroke-width: 1;
}

.axis {
  stroke: var(--rule);
  stroke-width: 1;
}

.thresh {
  stroke: var(--alert);
  stroke-width: 1;
  stroke-dasharray: 3 4;
  opacity: 0.8;
}

/* Axis labels are HTML, not SVG <text>. Inside the chart they would be drawn in
   user units and shrink with the viewBox: 14 units renders around 5px once the
   900-wide chart is squeezed into a 320px screen, which is exactly the problem
   this pass is fixing. As HTML they stay at their declared size at every width. */
.tick {
  position: absolute;
  left: 20px;
  padding: 1px 5px;
  border-radius: 3px;
  background: var(--panel);
  color: var(--muted);
  font: var(--t-label)/1.3 var(--mono);
  letter-spacing: 0.02em;
  font-variant-numeric: tabular-nums;
}

.tick.hi {
  top: 10px;
}

.tick.lo {
  bottom: 2px;
}

.tick.alert-above {
  left: auto;
  right: 20px;
  top: 6px;
  color: var(--alert);
}
</style>
