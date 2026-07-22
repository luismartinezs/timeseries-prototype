PY := .venv/bin/python

.PHONY: setup up down dev stop produce aggregate api web build query minutely \
        spike demo test test-a11y clean nuke purge

setup:            ## create the venv, install Python deps and web deps
	uv venv --python 3.12
	uv pip install kafka-python duckdb
	cd web && bun install

up:               ## start Redpanda + Console, wait for healthy
	docker compose up -d
	@echo "Redpanda on localhost:19092 | Console on http://localhost:8080"

down:             ## stop the containers
	docker compose down

dev:              ## run everything: producer, aggregator, API, Astro dev server
	./dev.sh

stop:             ## stop whatever dev.sh started (containers stay up)
	./stop.sh

# --- individual pieces, for separate terminals -------------------------

produce:          ## scrape Binance -> Redpanda
	$(PY) src/producer.py

aggregate:        ## Redpanda -> rolling windows -> DuckDB
	$(PY) src/aggregator.py

api:              ## JSON API over the DuckDB file (port 8787)
	$(PY) api/server.py

web:              ## Astro dev server (port 4321)
	cd web && bun run dev

build:            ## build the static site into web/dist
	cd web && bun run build

# --- inspecting without the UI -----------------------------------------

query:            ## print counts, latest windows, anomalies
	$(PY) src/query.py

minutely:         ## downsample the 5s rows into 1-minute buckets
	$(PY) src/query.py minutely

spike:            ## inject a synthetic outlier to trigger the detector
	$(PY) src/inject_spike.py

demo:             ## headless end-to-end: run both, inject a spike, show results
	./run_demo.sh

# --- checks -------------------------------------------------------------

test:             ## unit tests for the window math (no broker needed)
	$(PY) tests/test_windows.py

test-a11y:        ## WCAG contrast check: tokens and tinted surfaces (AAA for text)
	$(PY) tests/test_contrast.py

# --- teardown -----------------------------------------------------------
#
# Four levels, cheapest first. Each one is a superset of the one above it.
#
#   stop   local processes only, containers and data survive
#   down   containers too, data on disk survives
#   clean  every byte this project generated, tools stay installed
#   nuke   the above plus the venv and node_modules, back to a fresh clone
#   purge  the above plus the two Docker images, ~1GB reclaimed

clean:            ## delete generated data, logs and build output; keep containers
	rm -rf data .logs .logs_dev.txt web/dist web/.astro
	find . -name __pycache__ -type d -prune -not -path './.venv/*' -exec rm -rf {} +

nuke: stop clean  ## clean, plus the installed toolchains: back to a fresh clone
	docker compose down -v --remove-orphans
	rm -rf .venv web/node_modules

purge: nuke       ## nuke, plus the Redpanda images (~1GB); re-pulled on next 'make up'
	-docker image rm redpandadata/redpanda:v24.2.18 redpandadata/console:v2.7.2
