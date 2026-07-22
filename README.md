# timeseries-prototype

A streaming pipeline with a local UI. Redpanda for the event stream, a Python
worker for rolling windows and anomaly detection, DuckDB for storage, Astro + Vue
for the front end.

```
Binance API ──1/s──▶ Redpanda ──▶ aggregator ──▶ DuckDB ──▶ Python API ──▶ Astro + Vue
 (producer.py)     (market.ticks)  (windows +    (metrics,   (:8787)        (:4321)
                                    z-scores)    anomalies)
```

Two Python dependencies (`kafka-python`, `duckdb`) and four web ones (`astro`,
`vue`, `@astrojs/vue`, `zod`). No plotting library; the charts are inline SVG.

## Set it up

You need [Docker](https://docs.docker.com/engine/install/) with the Compose
plugin, [uv](https://docs.astral.sh/uv/getting-started/installation/) for the
Python side, and [bun](https://bun.sh/docs/installation) for the web side.
Python 3.12 is pinned in `make setup`, and uv will fetch it if it is missing.
Nothing else is required, and nothing is installed globally.

```bash
make setup   # uv venv + Python deps + bun install
make up      # Redpanda + Console in Docker
make dev     # producer, aggregator, API and Astro dev server together
```

Then open **http://localhost:4321**.

`make setup` is safe to re-run and takes about a minute on a cold cache. It
creates `.venv/` (~64MB) and `web/node_modules/` (~240MB), both inside the
project directory. `make up` pulls two images the first time, ~1GB total, and
those live in Docker's own storage rather than here.

What gets written where, once it is running:

| Path | What it is |
|---|---|
| `.venv/` | Python virtualenv, from `make setup` |
| `web/node_modules/` | web dependencies, from `make setup` |
| `data/metrics.duckdb` | every window and anomaly row, grows ~1MB/hour |
| `.logs/*.log` | one log per process, from `make dev` |
| `web/dist/`, `web/.astro/` | build output, from `make build` |

All six are gitignored. The Redpanda containers hold the topic itself, in
dev-container mode with no named volume, so the events live in the container's
writable layer and go away with the container.

Ports in use: **4321** web, **8787** API, **19092** Kafka, **9644** Redpanda
admin, **8080** Console. If one is taken, the API and the symbol list are
env-overridable (see Configuration); the rest are in `docker-compose.yml`.

Nothing will have happened in the market during the ten seconds you have been
watching, so trigger the detector by hand:

```bash
make spike               # +5% on BTCUSDT, watch it appear in the UI
.venv/bin/python src/inject_spike.py ETHUSDT -4
```

Individual pieces, if you would rather run them in separate terminals:

```bash
make produce     # scrape -> topic
make aggregate   # topic -> windows -> DuckDB
make api         # DuckDB -> JSON on :8787
make web         # Astro dev server on :4321
make build       # static build into web/dist
```

And without the UI at all:

```bash
make query       # counts, latest windows, anomalies as tables
make minutely    # the 1-minute downsample
make demo        # headless end-to-end run with an injected spike
make test        # window maths unit tests, no broker needed
make test-a11y   # WCAG contrast: tokens + tinted surfaces (AAA for text)
```

Redpanda Console is at http://localhost:8080 if you want to eyeball the raw topic.

## Tear it down

Four levels, cheapest first. Each is a superset of the one above it, so you can
stop wherever you like.

```bash
make stop    # kill the four local processes; containers and data survive
make down    # stop the containers too; data on disk survives
make clean   # delete everything this project generated; tools stay installed
make nuke    # the above, plus .venv and node_modules: back to a fresh clone
make purge   # the above, plus the two Redpanda images: ~1GB reclaimed
```

What each one actually removes:

- **`make stop`** kills the producer, aggregator, API and dev server by pattern,
  and asks Astro to release its dev-server lock file. Safe to run when nothing is
  up. The containers keep running and the topic keeps its messages.
- **`make down`** is `docker compose down`. The containers are deleted, and
  because Redpanda runs in dev-container mode with no named volume, the topic and
  its messages go with them. `data/metrics.duckdb` is untouched, so the UI still
  has history to show when you bring it back up.
- **`make clean`** removes `data/`, `.logs/`, `.logs_dev.txt`, `web/dist/`,
  `web/.astro/` and every `__pycache__` outside the venv. This is the one to
  reach for when you want a clean run rather than a clean machine.
- **`make nuke`** adds `docker compose down -v --remove-orphans` and deletes
  `.venv/` and `web/node_modules/`. Afterwards the directory holds only what is
  in git, and `make setup` puts it back.
- **`make purge`** additionally deletes the two pinned images. They are shared
  Docker state, not project state, so this is the only step that reaches outside
  the project directory. `make up` re-pulls them.

Two things none of these touch, both deliberate. Docker's build cache and any
images unrelated to this project are left alone; `docker system prune` is your
call to make, not a Makefile's. And nothing is written outside the project
directory in the first place, so there is no global install, no `~/.config`
entry and no system service to unwind.

To check it worked:

```bash
docker compose ps          # no rows
git status --short         # no untracked files
du -sh .                   # roughly the size of the checkout
```

## Architecture

Vertical slices, per `~/claymore/coding/vertical-slice-architecture.md`. Two axes,
as that document prescribes: the backend splits by feature, the frontend splits by
rendering mode.

```
src/            the pipeline itself
  producer.py     scrape -> topic
  aggregator.py   topic -> rolling windows -> DuckDB
  windows.py      pure window maths, no I/O
  store.py        DuckDB schema + writes
  config.py       every tunable, env-overridable
  query.py        CLI reader
  inject_spike.py synthetic outlier, to prove the detector fires

api/            one file per feature, no cross-slice imports
  shared.py       DB access, router, response wrapper, CORS
  slices/metrics.py     window series + the minutely downsample
  slices/anomalies.py   flag feed + incident collapsing
  slices/pipeline.py    layer-by-layer trace + health
  server.py       imports the slices, which is what registers their routes

web/src/
  shared/         types.ts (Zod), api.ts, usePoll.ts, tokens.css
  layouts/        BaseLayout.astro   <- the frontend's shared.ts
  components/static/       .astro only, ships zero JS
  components/interactive/  .vue only, hydrated islands
  pages/index.astro        composes the two
```

**Backend slices never import each other.** `metrics.py` and `anomalies.py` both
read the same DuckDB tables and neither knows the other exists. `shared.py` holds
only mechanical infrastructure: the connection, the router, the response wrapper.
If a rule about what the numbers *mean* ends up in there, it is in the wrong file.

**The frontend split is rendering mode, not feature.** A `.vue` file under
`static/` or an `.astro` file under `interactive/` is a bug. Only the four islands
that read live data ship JavaScript; the header, the explanation and the footer
are static HTML.

**One schema file.** All tables live in `src/store.py`. Slices own queries; the
schema owns table definitions.

**The contract is defined once.** `web/src/shared/types.ts` holds Zod schemas with
the TypeScript types derived from them, and `api.ts` validates every response at
the boundary. A shape change between Python and TypeScript surfaces as a readable
error at the fetch site instead of as `undefined` three components deep.

## What the UI shows

- **Status strip.** Is the queue up, is the database there, is anything still
  being written. The first thing to look at when the charts are empty.
- **The flagged count**, which is the one number the page is built around and
  the only thing on it set at display size. Everything else is context, and is
  sized and coloured to say so.
- **Live charts**, one per symbol, polled every 5s. Line is the window average,
  band is cheapest-to-dearest inside the window, red uprights are flagged windows.
  Below each, the peak-deviation strip with the alert threshold drawn in.
- **What the detector flagged**, defaulting to collapsed incidents with the raw
  flag feed one click away. Rows stay in time order and carry a severity edge, so
  a 7-sigma incident stops reading the same as a 3.1-sigma one without sorting
  the sequence away. The feed is capped and scrolls: an unbounded run of flags
  was half the page, which buried everything below it.
- **The same number, at every layer.** Press the button and it captures one price
  live at each stage: the raw API reply, the message on the topic with its key and
  offset, the window held in memory with its score, the row in DuckDB, and a query
  answering a question about the lot.

## The four pieces

**Event streaming.** Single-node Redpanda in dev-container mode. Kafka
wire-compatible, no ZooKeeper, no JVM, ~1GB RAM. Two listeners: `redpanda:9092`
container-to-container and `localhost:19092` for host scripts. Getting that pair
wrong is the usual reason a local Kafka setup refuses connections.

**Producer.** Binance's `/api/v3/ticker/bookTicker` is public, keyless, free, and
returns every requested symbol in one GET. One poll a second is far inside the
rate limit. HTTP is stdlib `urllib`, so the pipeline needs only two dependencies.

Events are keyed by symbol, so all ticks for a symbol hash to the same partition
and stay ordered. The topic is created explicitly with 3 partitions; auto-created
topics get 1, which quietly removes any parallelism you were counting on. The poll
loop sleeps the *remainder* of the interval rather than a flat second, so request
latency doesn't accumulate into drift.

**Aggregator.** Consumes with `poll(timeout_ms=500)`, keeps a `deque` per symbol
holding the last 60 seconds, and every 5 seconds writes one row per symbol.

`enable_auto_commit=False`. Offsets are committed *after* the DuckDB write commits,
so a crash between the two replays those ticks rather than losing them.
At-least-once, which is the right default when the sink is append-only.

The window maths lives in `windows.py` as pure functions over a deque, with no
Kafka or DuckDB imports. That is why `make test` needs no infrastructure.

**Storage.** DuckDB: embedded, columnar, no server, one file, and the aggregator
is its only writer. Columnar pays off on the read side, where the minutely rollup
scans one column across every row.

## Anomaly detection, and the bug worth knowing about

Each window produces two scores: `z_score`, how far the newest tick sits from the
window mean; and `peak_z`, the largest deviation *anywhere* in the window.

The first draft alerted on `z_score` and missed an injected spike completely. By
the time a window is flushed, several normal ticks have arrived behind the spike,
so the newest tick looks ordinary while the window it sits in obviously is not.
Detection runs on `peak_z` now, and
`test_spike_still_flagged_after_normal_ticks_follow_it` pins the behaviour.

A flag repeats on every flush until the odd sample ages out, so one real event
produces a run of rows. Correct for a "what did this window look like" table and
wrong for alerting, so `/api/anomalies/incidents` collapses consecutive flags for
the same `(symbol, kind)` into one incident and the UI shows that by default. The
raw feed is one click away, because hiding the behaviour would be worse than
explaining it.

The outlier also inflates the standard deviation it is measured against, capping
`peak_z` at roughly `(n-1)/sqrt(n)`. With `MIN_SAMPLES=20` the ceiling is about
4.2, comfortably above the threshold of 3. Drop `MIN_SAMPLES` much below that and
the ceiling falls under the threshold and nothing can ever fire.

There is also a `wide_spread` rule: bid/ask gap above 10 bps.

One more sharp edge, visible in any real run: on a near-flat series the standard
deviation collapses, so a single one-cent tick becomes a 4-sigma event. SOLUSDT
sat at 78.07 for a minute and still threw `price_drop_z-4.53`, an alert about a
0.01% move. Statistically correct, operationally useless. The fix is a floor on
relative movement before the z-test is allowed to fire. Left in deliberately: it
is the most instructive thing here about why naive z-score alerting gets muted in
production.

## Reading DuckDB while the aggregator is writing

DuckDB takes an exclusive file lock, so a second process cannot open the file, not
even read-only. The aggregator issues a `CHECKPOINT` after every flush, so the
file on disk is always consistent, and both the CLI and the API read a snapshot
copy. A deliberate prototype-scale trade. The point where "several processes need
to read this concurrently" becomes true is the point where DuckDB is the wrong
choice and QuestDB or ClickHouse earns its keep.

## Accessibility

The UI targets WCAG 2.2, at level AAA for text contrast and level AA everywhere
else. `make test-a11y` parses the colour tokens out of `web/src/shared/tokens.css`,
the sheet the app actually loads, and asserts every foreground/background pair in
both themes against **7:1** (SC 1.4.6) rather than the 4.5:1 AA minimum. Lowest
passing ratio is 7.21:1. AA is what the spec asks for, and it is also the point
where small mono text is legible without being comfortable, which on a dashboard
is not the same thing.

Text sizes all come from one scale in that same file. No component sets a raw
`font-size`, so the smallest text in the app is a single number in one place: the
floor is **14px**, used only for uppercase tracked labels, and body copy is 17px.
WCAG sets no minimum text size (SC 1.4.4 asks only that text survives 200% zoom),
but 10-12px dense mono is the most common real complaint about a dashboard, and
passing an automated check is not the same as being readable.

Contrast is checked on composited surfaces, not only on tokens. Several places
sit coloured text on a background tinted with that same colour, and every one of
those moves the background toward the foreground. None is a token, so a check
that reads only `:root` passes while the page does not: two of them shipped at
6.2:1 and 6.5:1 before this was written. The test resolves each tinted surface
the way a browser does, which means distinguishing `color-mix(… , var(--panel))`
(two opaque colours, interpolated in oklab) from `color-mix(… , transparent)`
(the tint at N% alpha, composited in sRGB). Treating the second as the first
reports up to 0.1 too high, and the numbers now agree with what Chrome paints to
within 0.03.

The chart axis labels are HTML positioned over the SVG rather than `<text>` inside
it. Inside, they are drawn in user units and scale with the viewBox: 14 units in a
900-wide chart renders around 5px once it is squeezed onto a 320px screen. The
same reason applies to the flag uprights, which were at `opacity: 0.32` and so sat
at 1.8:1 against the panel. They mark flagged windows, which is information, so
SC 1.4.11 applies and they are now at 0.75.

Beyond contrast: everything that scrolls is `tabindex="0"` with a `role` and an
`aria-label`, because a region that scrolls but cannot be focused is unreachable
by keyboard; focus is a 2px `--signal` outline clearing 3:1 on both surfaces;
heading levels never skip; `th` elements carry `scope`; tables have captions;
charts carry `role="img"` with a describing label; no information is carried by
colour alone; at 320px the body never scrolls sideways; `prefers-reduced-motion`
and `forced-colors` are honoured.

Chart gridlines sit below 3:1 on purpose; they are decoration.
SC 1.4.11 covers graphical objects *needed to understand the content*, which here
means the trace and the anomaly markers, and both clear it comfortably.

## Configuration

Everything in `src/config.py` reads an env var:

| Var | Default | Meaning |
|---|---|---|
| `SYMBOLS` | `BTCUSDT,ETHUSDT,SOLUSDT` | what to scrape |
| `POLL_SECONDS` | `1.0` | scrape interval |
| `WINDOW_SECONDS` | `60` | rolling window width |
| `EMIT_SECONDS` | `5` | how often a row is flushed |
| `MIN_SAMPLES` | `20` | ticks required before scoring starts |
| `Z_THRESHOLD` | `3.0` | sigmas that count as an anomaly |
| `BROKERS` | `localhost:19092` | Redpanda bootstrap |
| `DB_PATH` | `data/metrics.duckdb` | DuckDB file |
| `API_PORT` | `8787` | API port |

The web app reads `PUBLIC_API_URL` (default `http://127.0.0.1:8787`) and
`PUBLIC_SYMBOLS`.

```bash
SYMBOLS=BTCUSDT WINDOW_SECONDS=300 Z_THRESHOLD=2.5 make aggregate
```

## What a production version would add

State lives in the aggregator's memory, so restarting it loses partial windows and
running two of them double-counts. The fix is watermark-based windowing with
checkpointed state, or handing windowing to something that already solves it.

Beyond that: a schema on the topic (Avro or Protobuf in a registry) instead of raw
JSON, a dead-letter topic for unparseable events, Redpanda's Prometheus endpoint
on :9644 wired to consumer-lag alerting, and an auth story on the API, which is
currently wide open with `Access-Control-Allow-Origin: *` because it is a local
read-only dev tool.
