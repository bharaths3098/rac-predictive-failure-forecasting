# Reproducible entry points for the whole project.  `make help` lists them.
SHELL := /bin/bash
ROOT := $(CURDIR)
VENV ?= $(HOME)/.cache/rac-venv
PY := $(VENV)/bin/python
CARGO_TARGET_DIR ?= $(ROOT)/rust/target
MVN ?= mvn
export CARGO_TARGET_DIR
export RAC_PYTHON := $(PY)

.PHONY: help setup data train build java dashboard test conformance bench analyze sim demo cmapss demo-cmapss arena stacks stacks-bench mlcompare paper clean
help:
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | sed 's/:.*##/ -/' | column -t -s'-' ; true

setup: ## create the Python venv and install the Python/Node dependencies
	python3 -m venv $(VENV)
	$(VENV)/bin/pip install -q -r requirements.txt
	cd dashboard && npm install --no-audit --no-fund

data: ## generate the synthetic run-to-failure fleet
	cd ml && $(PY) synth.py --out ../data/synthetic

train: data ## train the four baselines, export the served models, write golden traces
	cd ml && $(PY) -W ignore train.py
	$(PY) scripts/make_replay.py

build: ## build the Rust workspace (service, load generator, broker)
	cd rust && cargo build --release

java: ## build the Java reference service (needs Maven; works on a JRE-only machine via ecj)
	cd java_service && $(MVN) -q -DskipTests package

dashboard: ## build the Svelte dashboard
	cd dashboard && npm run build

test: ## unit tests (Rust, Python)
	cd rust && cargo test --release
	$(PY) -m pytest -q tests

conformance: ## verify that the Rust, Python and Java services compute the same function
	bash scripts/conformance.sh

bench: ## run the complete benchmark campaign (about 1 hour; keep the machine idle)
	$(PY) bench/run_experiments.py --stage all

analyze: ## statistics, figures, queueing model, dashboard data and result tables from results/raw
	$(PY) bench/analyze.py
	$(PY) sim/queue_sim.py
	$(PY) bench/analyze.py
	$(PY) bench/make_tables.py

demo: build dashboard ## start broker + service + simulator and serve the dashboard on :8780
	bash scripts/demo.sh

cmapss: ## convert NASA C-MAPSS (SRC=path/to/CMAPSSData.zip), train on it, export the model to runs/cmapss_fd001
	cd ml && $(PY) real_data.py cmapss --src $(SRC) --subset FD001 --shift-subset FD003 --out ../data/cmapss_fd001
	cd ml && $(PY) -W ignore train.py --data ../data/cmapss_fd001 --out ../runs/cmapss_fd001
	$(PY) bench/analyze.py

demo-cmapss: build dashboard ## real-time replay of C-MAPSS (1 reading per engine per second; CYCLE_SECONDS=0.2 to accelerate)
	bash scripts/demo_cmapss.sh

stacks: ## build the three frontends (Svelte, React, Angular) and the Java services
	cd stacks && npm install --no-audit --no-fund && for a in svelte react angular; do (cd $$a && npm install --no-audit --no-fund && npm run build); done
	cd java_service && $(MVN) -q -DskipTests package

arena: build dashboard stacks ## live comparison of the five stacks on the same telemetry (LOAD=high for 2000 msg/s, REAL=1 for C-MAPSS)
	bash scripts/arena.sh

stacks-bench: ## controlled measurement of the five stacks (about 50 minutes; needs Firefox and geckodriver)
	$(PY) stacks/static_metrics.py
	taskset -c 1,5,2,6 $(PY) stacks/measure.py --reps 5
	$(PY) stacks/analyze_stacks.py

mlcompare: ## train the same network in Burn, PyTorch, TensorFlow, NumPy and Java (needs the TensorFlow venv, see docs/RESULTS_ML_COMPARE.md)
	$(PY) ml_compare/run_all.py && $(PY) ml_compare/evaluate.py && $(PY) ml_compare/report.py

extra: ## supplementary service experiments (parse cost, C-MAPSS model, overload) then their analysis (about 70 min)
	scripts/extra_experiments.sh
	$(PY) bench/analyze_extra.py

paper: ## regenerate the manuscript tables and figures from results/ and compile paper/main.pdf (needs LaTeX)
	$(PY) stacks/make_figures.py && $(PY) paper/make_paper_assets.py
	cd paper && pdflatex -interaction=nonstopmode main.tex >/dev/null && bibtex main >/dev/null && pdflatex -interaction=nonstopmode main.tex >/dev/null && pdflatex -interaction=nonstopmode main.tex >/dev/null

clean:
	rm -rf results/raw dashboard/dist
