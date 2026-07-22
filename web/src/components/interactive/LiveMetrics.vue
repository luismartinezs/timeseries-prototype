<script setup lang="ts">
/**
 * Interactive island: the live per-symbol charts plus the KPI strip.
 *
 * Owns its own polling. It is the only component that knows how often the
 * aggregator flushes, which it learns from the API rather than hard-coding.
 */
import { computed } from 'vue'
import SymbolChart from './SymbolChart.vue'
import { fetchMetrics } from '../../shared/api'
import { usePoll } from '../../shared/usePoll'

const props = withDefaults(defineProps<{ intervalMs?: number; limit?: number }>(), {
  intervalMs: 5000,
  limit: 240,
})

const { data, error, loading, lastUpdated } = usePoll(
  (signal) => fetchMetrics(props.limit, signal),
  props.intervalMs,
)

const cfg = computed(() => data.value?.config ?? null)
const series = computed(() => data.value?.series ?? [])

const observedMinutes = computed(() => {
  const d = data.value
  if (!d?.firstWindow || !d?.lastWindow) return 0
  return (Date.parse(d.lastWindow) - Date.parse(d.firstWindow)) / 60000
})

const totalFlagged = computed(() =>
  series.value.reduce((sum, s) => sum + s.flaggedAt.length, 0),
)
</script>

<template>
  <section>
    <h2 id="live">
      Live
      <span v-if="lastUpdated" class="stamp">
        updated {{ lastUpdated.toLocaleTimeString(undefined, { hour12: false }) }}
      </span>
    </h2>

    <p v-if="error" class="error panel" role="alert">{{ error }}</p>
    <p v-else-if="loading" class="muted">Loading the first window…</p>

    <template v-if="data">
      <dl class="kpis panel">
        <div class="kpi lead" :class="{ hot: totalFlagged > 0 }">
          <dt>windows flagged</dt>
          <dd>{{ totalFlagged.toLocaleString() }}</dd>
          <p class="of">of {{ data.totalWindows.toLocaleString() }} stored</p>
        </div>
        <div class="kpi">
          <dt>minutes observed</dt>
          <dd>{{ observedMinutes.toFixed(0) }}</dd>
        </div>
        <div class="kpi">
          <dt>symbols tracked</dt>
          <dd>{{ series.length }}</dd>
        </div>
      </dl>

      <p v-if="cfg" class="caption muted">
        A summary is written every {{ cfg.emitSeconds }}s per symbol, each describing
        the previous {{ cfg.windowSeconds }}s of prices. Anything
        {{ cfg.zThreshold }} standard deviations from its own window average is
        flagged, once at least {{ cfg.minSamples }} prices have arrived.
      </p>

      <p v-if="!series.length" class="muted">
        No windows yet. Start the producer and aggregator, then this fills in.
      </p>

      <SymbolChart
        v-for="s in series"
        :key="s.symbol"
        :series="s"
        :threshold="cfg?.zThreshold ?? 3"
        :window-seconds="cfg?.windowSeconds ?? 60"
      />
    </template>
  </section>
</template>

<style scoped>
.stamp {
  font: var(--t-label)/1 var(--mono);
  letter-spacing: 0.08em;
  color: var(--muted);
  text-transform: none;
}

/* Three cells, not four, and deliberately unequal. The flagged count is the only
   number on this page anyone is actually watching for, so it gets the wide cell,
   the display size and the tint; the rest are context and are sized down to say
   so. "windows stored" stopped being its own cell and became the denominator of
   the one number it was only ever there to give scale to. */
.kpis {
  display: grid;
  grid-template-columns: minmax(230px, 1.4fr) repeat(2, minmax(130px, 1fr));
  overflow: hidden;
  margin: 0 0 0.8em;
}

.kpi {
  display: flex;
  flex-direction: column;
  padding: 18px 22px;
  border-left: 1px solid var(--rule);
}

.kpi:first-child {
  border-left: 0;
}

.kpi dt {
  order: 2;
  margin-top: 6px;
  font: 500 var(--t-label)/1 var(--mono);
  letter-spacing: 0.13em;
  text-transform: uppercase;
  color: var(--muted);
}

.kpi dd {
  order: 1;
  margin: 0;
  font: 600 var(--t-kpi-sm)/1.05 var(--mono);
  letter-spacing: -0.03em;
  font-variant-numeric: tabular-nums;
}

.lead {
  justify-content: center;
  padding: 22px;
}

.lead dd {
  font-size: var(--t-kpi);
  letter-spacing: -0.045em;
}

.lead .of {
  order: 3;
  margin: 3px 0 0;
  font: var(--t-sm)/1.3 var(--mono);
  color: var(--muted);
  font-variant-numeric: tabular-nums;
}

/* Tinted only when the count is non-zero. A quiet run should look quiet; an
   alert-coloured 0 would be the dashboard crying wolf at itself. */
.hot {
  background: color-mix(in oklab, var(--alert) 5%, var(--panel));
}

.hot dd {
  color: var(--alert);
}

/* Three cells will not fit at phone width, and the lead cell is the one that has
   to survive: it drops to full width and the two context figures share a row. */
@media (max-width: 560px) {
  .kpis {
    grid-template-columns: repeat(2, 1fr);
  }

  .lead {
    grid-column: 1 / -1;
    border-bottom: 1px solid var(--rule);
  }

  .lead + .kpi {
    border-left: 0;
  }
}

.caption {
  font-size: var(--t-sm);
  line-height: 1.5;
  max-width: 72ch;
  margin: 0 0 1.6em;
}

.error {
  color: var(--alert);
  padding: 14px 18px;
  font-size: var(--t-base);
  border-color: var(--alert);
}
</style>
