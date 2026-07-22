<script setup lang="ts">
/**
 * Interactive island: the same price shown at every layer of the stack.
 *
 * Refetched on demand rather than polled, because each call makes a live HTTP
 * request to Binance and reads the tail of the topic. Cheap, but not something
 * to do every five seconds unprompted.
 */
import { computed, ref } from 'vue'
import { fetchTrace } from '../../shared/api'
import { hasError, type TraceResponse } from '../../shared/types'

const props = defineProps<{ symbols: string[] }>()

const symbol = ref(props.symbols[0] ?? 'BTCUSDT')
const data = ref<TraceResponse | null>(null)
const error = ref<string | null>(null)
const loading = ref(false)

async function load() {
  loading.value = true
  error.value = null
  try {
    data.value = await fetchTrace(symbol.value)
  } catch (cause) {
    error.value = (cause as Error).message
  } finally {
    loading.value = false
  }
}

const pretty = (v: unknown) => JSON.stringify(v, null, 2)

const api = computed(() => data.value?.stages.api)
const event = computed(() => data.value?.stages.event)
const win = computed(() => data.value?.stages.window)
const storage = computed(() => data.value?.stages.storage)
</script>

<template>
  <section>
    <h2 id="layers">The same number, at every layer</h2>
    <p class="lede muted">
      Follow one price all the way through. Each box is captured live from the
      running system when you press the button, not an illustration.
    </p>

    <div class="toolbar">
      <label for="trace-symbol">Symbol</label>
      <select id="trace-symbol" v-model="symbol">
        <option v-for="s in symbols" :key="s" :value="s">{{ s }}</option>
      </select>
      <button type="button" :disabled="loading" @click="load">
        {{ loading ? 'Capturing…' : data ? 'Capture again' : 'Capture a trace' }}
      </button>
    </div>

    <p v-if="error" class="error panel" role="alert">{{ error }}</p>

    <ol v-if="data" class="chain">
      <li class="stage">
        <div class="rail"><span class="n">1</span></div>
        <div class="body">
          <div class="head">
            <h3>The source</h3>
            <span v-if="api && !hasError(api)" class="shape">{{ api.shape }}</span>
          </div>
          <p class="blurb">
            A public web address answers with today&rsquo;s buy and sell price. Two
            strings of text. No timestamp, no history, nothing to compare against.
          </p>
          <p v-if="api && hasError(api)" class="stage-error">{{ api.error }}</p>
          <template v-else-if="api">
            <p class="url"><code>GET {{ api.url }}</code></p>
            <pre tabindex="0" role="region" aria-label="Raw API response">{{ pretty(api.body) }}</pre>
          </template>
        </div>
      </li>

      <li class="stage">
        <div class="rail"><span class="n">2</span></div>
        <div class="body">
          <div class="head">
            <h3>The event</h3>
            <span v-if="event && !hasError(event)" class="shape">{{ event.shape }}</span>
          </div>
          <p class="blurb">
            The reply is turned into numbers, stamped with the moment it arrived, and
            appended to the queue. <b>key</b> is the coin, which keeps one coin&rsquo;s
            events in order. <b>offset</b> is its position in the log, so a reader that
            dies resumes from the number it last finished.
          </p>
          <p v-if="event && hasError(event)" class="stage-error">{{ event.error }}</p>
          <pre v-else-if="event" tabindex="0" role="region" aria-label="Message on the queue">{{
            pretty({
              topic: event.topic,
              partition: event.partition,
              offset: event.offset,
              timestampMs: event.timestampMs,
              key: event.key,
              value: event.value,
            })
          }}</pre>
        </div>
      </li>

      <li class="stage">
        <div class="rail"><span class="n">3</span></div>
        <div class="body">
          <div class="head">
            <h3>The window, and the verdict</h3>
            <span v-if="win && !hasError(win)" class="shape">{{ win.shape }}</span>
          </div>
          <p class="blurb">
            The reader holds the last stretch of prices in memory and boils them down.
            Then it asks the only question that matters: was anything in that stretch
            far from the stretch&rsquo;s own average?
          </p>
          <p v-if="win && hasError(win)" class="stage-error">{{ win.error }}</p>
          <template v-else-if="win">
            <p class="sublabel">last few events held <span>[time, price, gap]</span></p>
            <pre tabindex="0" role="region" aria-label="Events held in memory">{{
              win.heldSample.map((s) => `[${s.t}, ${s.mid}, ${s.spread}]`).join('\n')
            }}</pre>
            <p class="sublabel">boiled down to</p>
            <pre tabindex="0" role="region" aria-label="Window statistics">{{ pretty(win.stats) }}</pre>
            <p class="sublabel">scored</p>
            <pre tabindex="0" role="region" aria-label="Anomaly verdict">{{
              pretty({ peakZ: win.peakZ, threshold: win.threshold, verdict: win.verdict })
            }}</pre>
          </template>
        </div>
      </li>

      <li class="stage">
        <div class="rail"><span class="n">4</span></div>
        <div class="body">
          <div class="head">
            <h3>The stored row</h3>
            <span v-if="storage && !hasError(storage)" class="shape">{{ storage.shape }}</span>
          </div>
          <p class="blurb">
            That summary is written to a single file on disk. The individual events are
            never stored, which is why minutes of watching cost hundreds of rows instead
            of thousands.
          </p>
          <p v-if="storage && hasError(storage)" class="stage-error">{{ storage.error }}</p>
          <template v-else-if="storage">
            <div class="scroll panel" tabindex="0" role="region" aria-label="Latest stored metric row">
              <table>
                <thead>
                  <tr><th v-for="c in storage.metricCols" :key="c" scope="col">{{ c }}</th></tr>
                </thead>
                <tbody>
                  <tr><td v-for="(v, i) in storage.metricRow" :key="i">{{ v }}</td></tr>
                </tbody>
              </table>
            </div>
            <template v-if="storage.anomalyRow.length">
              <p class="sublabel">and when the verdict is not <code>normal</code></p>
              <div class="scroll panel" tabindex="0" role="region" aria-label="Latest anomaly row">
                <table>
                  <thead>
                    <tr><th v-for="c in storage.anomalyCols" :key="c" scope="col">{{ c }}</th></tr>
                  </thead>
                  <tbody>
                    <tr><td v-for="(v, i) in storage.anomalyRow" :key="i">{{ v }}</td></tr>
                  </tbody>
                </table>
              </div>
            </template>
          </template>
        </div>
      </li>

      <li v-if="storage && !hasError(storage)" class="stage">
        <div class="rail"><span class="n">5</span></div>
        <div class="body">
          <div class="head">
            <h3>The answer</h3>
            <span class="shape">the whole run, one query</span>
          </div>
          <p class="blurb">
            And now you can ask questions of it. This is the entire run summarised by a
            single query, which is the point of having stored it this way.
          </p>
          <pre tabindex="0" role="region" aria-label="Rollup query">{{ storage.rollupSql }}</pre>
          <div class="scroll panel" tabindex="0" role="region" aria-label="Rollup result">
            <table>
              <thead>
                <tr><th v-for="c in storage.rollupCols" :key="c" scope="col">{{ c }}</th></tr>
              </thead>
              <tbody>
                <tr v-for="(row, i) in storage.rollupRows" :key="i">
                  <td v-for="(v, j) in row" :key="j">{{ v }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      </li>
    </ol>
  </section>
</template>

<style scoped>
.lede {
  font-size: var(--t-body);
  max-width: 64ch;
  margin: 0 0 1.4em;
}

.toolbar {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
  margin: 0 0 1.6em;
  font: var(--t-base)/1 var(--mono);
}

label {
  color: var(--muted);
  letter-spacing: 0.1em;
  text-transform: uppercase;
  font-size: var(--t-label);
}

select,
button {
  font: var(--t-base)/1 var(--mono);
  padding: 11px 14px;
  border-radius: 3px;
  border: 1px solid var(--rule);
  background: var(--panel);
  color: var(--ink);
  cursor: pointer;
  box-shadow: var(--shadow);
  transition: box-shadow 120ms ease, transform 120ms ease;
}

select:hover {
  border-color: var(--signal);
  box-shadow: var(--shadow-lift);
}

/* The one primary action on the page, so it is the one filled control. */
button {
  color: var(--signal);
  border-color: var(--signal);
  background: color-mix(in oklab, var(--signal) 4%, var(--panel));
  font-weight: 600;
}

button:hover:not(:disabled) {
  background: color-mix(in oklab, var(--signal) 7%, var(--panel));
  box-shadow: var(--shadow-lift);
}

button:active:not(:disabled) {
  transform: translateY(1px);
  box-shadow: var(--shadow);
}

button:disabled {
  color: var(--muted);
  border-color: var(--rule);
  background: var(--panel);
  box-shadow: none;
  cursor: progress;
}

.chain {
  list-style: none;
  margin: 0;
  padding: 0;
}

.stage {
  display: grid;
  grid-template-columns: 44px 1fr;
}

.rail {
  display: flex;
  flex-direction: column;
  align-items: center;
  padding-top: 2px;
}

.n {
  flex: none;
  width: 26px;
  height: 26px;
  border-radius: 50%;
  border: 1px solid var(--signal);
  color: var(--signal);
  background: var(--ground);
  display: grid;
  place-items: center;
  font: 600 var(--t-label)/1 var(--mono);
}

.rail::after {
  content: '';
  flex: 1;
  width: 1px;
  background: var(--rule);
  margin-top: 6px;
}

.stage:last-child .rail::after {
  background: transparent;
}

.body {
  padding: 0 0 26px 4px;
  min-width: 0;
}

.head {
  display: flex;
  flex-wrap: wrap;
  gap: 10px 14px;
  align-items: baseline;
}

.shape {
  font: var(--t-label)/1 var(--mono);
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: var(--muted);
  /* Panel rather than an ink tint: these badges sit on the page, and the page is
     already the darker surface, so tinting it further put this at 6.5:1. Lifting
     to panel reads the same way and matches the pills in the page header. */
  background: var(--panel);
  border-radius: 999px;
  padding: 4px 10px;
}

.blurb {
  margin: 0.6em 0 1em;
  font-size: var(--t-base);
  line-height: 1.6;
  color: var(--muted);
  max-width: 70ch;
}

.blurb b {
  color: var(--ink);
  font-weight: 600;
}

.sublabel {
  margin: 1.1em 0 0.4em;
  font: 500 var(--t-label)/1 var(--mono);
  letter-spacing: 0.12em;
  text-transform: uppercase;
  color: var(--muted);
}

.sublabel span {
  text-transform: none;
  letter-spacing: 0.02em;
}

.url {
  margin: 0 0 0.8em;
}

.url code {
  color: var(--signal);
  font-size: var(--t-sm);
  word-break: break-all;
}

/* Panel on ground is already a visible step, so the border was the third device
   doing one job, alongside the background and the shadow. */
pre {
  margin: 0;
  background: var(--panel);
  border-radius: 4px;
  padding: 12px 14px;
  overflow-x: auto;
  font: var(--t-sm)/1.5 var(--mono);
  box-shadow: var(--shadow);
}

table {
  border-collapse: collapse;
  width: 100%;
  font: var(--t-label)/1.5 var(--mono);
  font-variant-numeric: tabular-nums;
}

th,
td {
  text-align: left;
  padding: 6px 12px;
  border-bottom: 1px solid var(--rule);
  white-space: nowrap;
}

tr:last-child td {
  border-bottom: 0;
}

th {
  color: var(--muted);
  font-weight: 500;
  font-size: var(--t-label);
  letter-spacing: 0.1em;
  text-transform: uppercase;
}

.stage-error,
.error {
  color: var(--alert);
  font-size: var(--t-base);
  margin: 0;
}

.error {
  padding: 14px 18px;
  border-color: var(--alert);
}
</style>
