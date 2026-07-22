<script setup lang="ts">
/**
 * Interactive island: is each layer actually up?
 *
 * The first thing to look at when the charts are empty, and the reason the page
 * can tell you "the producer is not running" instead of just showing nothing.
 */
import { computed } from 'vue'
import { fetchHealth } from '../../shared/api'
import { usePoll } from '../../shared/usePoll'

const props = withDefaults(defineProps<{ intervalMs?: number }>(), { intervalMs: 8000 })

const { data, error } = usePoll((signal) => fetchHealth(signal), props.intervalMs)

const broker = computed(() => data.value?.broker ?? null)
const storage = computed(() => data.value?.storage ?? null)

const staleSeconds = computed(() => {
  const last = storage.value?.lastWindow
  return last ? (Date.now() - Date.parse(last)) / 1000 : null
})

/** Two flushes without a new row means the aggregator has stopped writing. */
const flowing = computed(() => staleSeconds.value !== null && staleSeconds.value < 20)
</script>

<template>
  <div class="strip panel" role="status" aria-live="polite">
    <span v-if="error" class="item bad">API unreachable: {{ error }}</span>

    <template v-else-if="data">
      <span class="item" :class="broker?.up ? 'ok' : 'bad'">
        <span class="dot" aria-hidden="true"></span>
        <span class="label">queue</span>
        <span class="value">{{
          broker?.up ? `${broker.topic} · ${broker.partitions} partitions` : 'unreachable'
        }}</span>
      </span>

      <span class="item" :class="storage?.up ? 'ok' : 'bad'">
        <span class="dot" aria-hidden="true"></span>
        <span class="label">storage</span>
        <span class="value">{{
          storage?.up ? `${storage.rows?.toLocaleString()} rows` : 'no database yet'
        }}</span>
      </span>

      <span class="item" :class="flowing ? 'ok' : 'warn'">
        <span class="dot" aria-hidden="true"></span>
        <span class="label">flow</span>
        <span class="value">{{
          staleSeconds === null
            ? 'nothing written yet'
            : flowing
              ? 'live'
              : `stalled ${Math.round(staleSeconds)}s`
        }}</span>
      </span>
    </template>

    <span v-else class="item muted">checking…</span>
  </div>
</template>

<style scoped>
.strip {
  display: flex;
  flex-wrap: wrap;
  gap: 0;
  overflow: hidden;
  margin: 0 0 2.4em;
}

.item {
  display: flex;
  align-items: baseline;
  gap: 8px;
  padding: 11px 16px;
  border-left: 1px solid var(--rule);
  font: var(--t-label)/1 var(--mono);
}

.item:first-child {
  border-left: 0;
}

.label {
  color: var(--muted);
  letter-spacing: 0.12em;
  text-transform: uppercase;
  font-size: var(--t-label);
}

.value {
  color: var(--ink);
}

/* State is carried by the word as well as the colour, so the dot is decoration. */
.dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  align-self: center;
  background: var(--muted);
}

.ok .dot {
  background: var(--up);
}

.warn .dot {
  background: var(--signal);
}

.bad .dot {
  background: var(--alert);
}

.bad .value,
.bad {
  color: var(--alert);
}
</style>
