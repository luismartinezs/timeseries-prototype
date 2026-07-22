<script setup lang="ts">
/**
 * Interactive island: what the detector flagged.
 *
 * Defaults to incidents rather than raw flags. The aggregator re-flags on every
 * flush while an odd sample is still inside the rolling window, so the raw feed
 * shows one real event as a run of near-identical rows. Collapsed is what a
 * person wants; raw is there to make the behaviour visible rather than hide it.
 */
import { computed, ref } from 'vue'
import { fetchAnomalies, fetchIncidents, fmtPrice, fmtTime, fmtZ } from '../../shared/api'
import { usePoll } from '../../shared/usePoll'

const props = withDefaults(defineProps<{ intervalMs?: number }>(), { intervalMs: 5000 })

const view = ref<'incidents' | 'raw'>('incidents')

const incidents = usePoll((signal) => fetchIncidents(signal), props.intervalMs)
const raw = usePoll((signal) => fetchAnomalies(50, signal), props.intervalMs)

const error = computed(() => incidents.error.value ?? raw.error.value)
const rows = computed(() => incidents.data.value?.incidents ?? [])
const items = computed(() => raw.data.value?.items ?? [])
const collapsedFrom = computed(() => incidents.data.value?.collapsedFrom ?? 0)

const duration = (startedAt: string, endedAt: string) => {
  const secs = Math.round((Date.parse(endedAt) - Date.parse(startedAt)) / 1000)
  return secs < 60 ? `${secs}s` : `${Math.round(secs / 60)}m`
}

/**
 * Severity band from the score, used to weight a row visually.
 *
 * Rows stay in time order, because "when" is what you scan a feed for. The band
 * is what lets a 7.8-sigma incident stop looking identical to a 3.1-sigma one
 * without resorting to sorting, which would destroy the sequence.
 *
 * The cut at 4 is not arbitrary: the outlier inflates the deviation it is
 * measured against, so peak_z saturates near (n-1)/sqrt(n), about 4.2 at the
 * default MIN_SAMPLES. Anything at or past 4 is therefore pinned at the ceiling
 * and is as extreme as this detector can report.
 */
const severity = (z: number) => (Math.abs(z) >= 4 ? 'high' : Math.abs(z) >= 3.5 ? 'mid' : 'low')
</script>

<template>
  <section>
    <h2 id="flagged">What the detector flagged</h2>

    <div class="toolbar" role="group" aria-label="Choose how flags are grouped">
      <button
        type="button"
        :aria-pressed="view === 'incidents'"
        :class="{ on: view === 'incidents' }"
        @click="view = 'incidents'"
      >
        Incidents ({{ rows.length }})
      </button>
      <button
        type="button"
        :aria-pressed="view === 'raw'"
        :class="{ on: view === 'raw' }"
        @click="view = 'raw'"
      >
        Every flag ({{ collapsedFrom }})
      </button>
    </div>

    <p v-if="error" class="error panel" role="alert">{{ error }}</p>

    <div
      v-if="view === 'incidents'"
      class="feed panel"
      tabindex="0"
      role="region"
      aria-label="Collapsed incidents, scrollable"
    >
      <table>
        <caption class="sr-only">
          Consecutive flags for the same symbol and kind, collapsed into one incident
        </caption>
        <thead>
          <tr>
            <th scope="col">started</th>
            <th scope="col">symbol</th>
            <th scope="col">kind</th>
            <th scope="col" class="num">worst</th>
            <th scope="col" class="num">flags</th>
            <th scope="col" class="num">lasted</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="row in rows"
            :key="`${row.symbol}-${row.startedAt}`"
            :class="`sev-${severity(row.worstZ)}`"
          >
            <td class="when">{{ fmtTime(row.startedAt) }}</td>
            <td class="sym">{{ row.symbol }}</td>
            <td class="kind">{{ row.kind.replace('_', ' ') }}</td>
            <td class="num score">{{ fmtZ(row.worstZ) }}</td>
            <td class="num meta">{{ row.flags }}</td>
            <td class="num meta">{{ duration(row.startedAt, row.endedAt) }}</td>
          </tr>
          <tr v-if="!rows.length">
            <td colspan="6" class="empty muted">
              Nothing flagged yet. Prices have stayed inside their own recent
              range, which is what a quiet market looks like from here.
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <div v-else class="feed panel" tabindex="0" role="region" aria-label="Every individual flag, scrollable">
      <table>
        <caption class="sr-only">Every window the detector flagged, most recent first</caption>
        <thead>
          <tr>
            <th scope="col">time</th>
            <th scope="col">symbol</th>
            <th scope="col" class="num">price</th>
            <th scope="col" class="num">window avg</th>
            <th scope="col" class="num">peak z</th>
            <th scope="col">reason</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="item in items"
            :key="`${item.symbol}-${item.detectedAt}`"
            :class="`sev-${severity(item.peakZ)}`"
          >
            <td class="when">{{ fmtTime(item.detectedAt) }}</td>
            <td class="sym">{{ item.symbol }}</td>
            <td class="num meta">{{ fmtPrice(item.lastMid) }}</td>
            <td class="num meta">{{ fmtPrice(item.avgMid) }}</td>
            <td class="num score">{{ fmtZ(item.peakZ) }}</td>
            <td class="kind">{{ item.kind.replace('_', ' ') }}</td>
          </tr>
          <tr v-if="!items.length">
            <td colspan="6" class="empty muted">
              Nothing flagged yet. Prices have stayed inside their own recent
              range, which is what a quiet market looks like from here.
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <p class="caption muted">
      A flag repeats on every flush until the odd price ages out of the rolling
      window, which is why {{ collapsedFrom }} flags collapse into
      {{ rows.length }} incidents. Real alerting would page on the incident, not
      on each flag.
    </p>
  </section>
</template>

<style scoped>
.toolbar {
  display: flex;
  gap: 8px;
  margin: 0 0 12px;
}

button {
  font: var(--t-base)/1 var(--mono);
  letter-spacing: 0.04em;
  padding: 11px 16px;
  border-radius: 3px;
  border: 1px solid var(--rule);
  background: var(--panel);
  color: var(--muted);
  cursor: pointer;
  box-shadow: var(--shadow);
  transition: box-shadow 120ms ease, transform 120ms ease;
}

button:hover {
  color: var(--ink);
  border-color: var(--signal);
  box-shadow: var(--shadow-lift);
}

/* Rises under the pointer, presses down on the click. The only motion on the
   page, and it is feedback rather than decoration. */
button:active {
  transform: translateY(1px);
  box-shadow: var(--shadow);
}

button.on {
  color: var(--signal);
  border-color: var(--signal);
  background: color-mix(in oklab, var(--signal) 5%, var(--panel));
}

/* A run of any length used to render in full, so 67 incidents made this section
   roughly half the page and buried everything under it. Capped and scrolled, the
   feed occupies the space it deserves and the header stays put while you read. */
.feed {
  max-height: 27rem;
  overflow: auto;
  overscroll-behavior: contain;
}

/* Separate, not collapse: a collapsed border belongs to the table rather than to
   the cell, and a sticky <th> leaves it behind when it scrolls. The header rule
   is drawn as an inset shadow on the cell itself so it travels with it. */
table {
  border-collapse: separate;
  border-spacing: 0;
  width: 100%;
  font: var(--t-base)/1.5 var(--mono);
  font-variant-numeric: tabular-nums;
}

th,
td {
  text-align: left;
  padding: 9px 14px;
  white-space: nowrap;
}

td {
  border-bottom: 1px solid var(--rule);
}

tbody tr:last-child td {
  border-bottom: 0;
}

th {
  position: sticky;
  top: 0;
  z-index: 1;
  background: var(--panel);
  box-shadow: inset 0 -1px 0 var(--rule);
  color: var(--muted);
  font-weight: 500;
  font-size: var(--t-label);
  letter-spacing: 0.13em;
  text-transform: uppercase;
}

tbody tr:hover {
  background: color-mix(in oklab, var(--ink) 4%, transparent);
}

.num {
  text-align: right;
}

/* Three ranks inside one row. The score is what the row is about, so it carries
   the weight; when and which symbol are how you find it; flags and duration are
   footnotes and are pushed back to muted. Ranking the columns is what stops 67
   near-identical rows from reading as an undifferentiated wall. */
.score {
  font-weight: 600;
  color: var(--ink);
}

.sym {
  color: var(--ink);
}

.when,
.meta {
  color: var(--muted);
}

/* Was a bordered red chip repeated on every single row, which made the least
   informative column the loudest thing in the table. The sign on the score
   already says spike or drop; this is here for the kinds that it does not. */
.kind {
  color: var(--muted);
  font-size: var(--t-sm);
}

/* Severity is a left edge rather than a colour on the number, so it survives
   being read by someone who cannot separate the reds, and so the score itself
   stays legible ink. The number beside it is always the literal value, so no
   information lives in the stripe alone. */
.sev-low td:first-child {
  box-shadow: inset 3px 0 0 var(--rule);
}

.sev-mid td:first-child {
  box-shadow: inset 3px 0 0 color-mix(in oklab, var(--alert) 62%, transparent);
}

.sev-high td:first-child {
  box-shadow: inset 3px 0 0 var(--alert);
}

.sev-high .score {
  color: var(--alert);
}

.empty {
  white-space: normal;
  padding: 22px 16px;
  max-width: 52ch;
}

.caption {
  font-size: var(--t-sm);
  line-height: 1.5;
  max-width: 72ch;
  margin: 0.8em 0 0;
}

.error {
  color: var(--alert);
  padding: 14px 18px;
  font-size: var(--t-base);
  border-color: var(--alert);
}
</style>
