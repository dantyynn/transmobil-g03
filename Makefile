# Sous Windows sans make : python -m transmobil.pipeline <train|calibrate|evaluate|all>
PY ?= python
export PYTHONPATH := src

.PHONY: data simulate train calibrate evaluate all predict serve dashboard replay test lint cov rapport agent-eval typecheck
data:
	$(PY) -c "from transmobil.data import load_trips, temporal_split; \
t=load_trips(); a,b,c=temporal_split(t); print(len(a),len(b),len(c))"
simulate:
	$(PY) -m transmobil.data.simulator --out data/sim/trips_2025.parquet
train:
	$(PY) -m transmobil.pipeline train
calibrate:
	$(PY) -m transmobil.pipeline calibrate
evaluate:
	$(PY) -m transmobil.pipeline evaluate
all: train calibrate evaluate
predict:
	$(PY) -m transmobil.predict_test --input data/raw/test_cache.csv --output predictions.csv
serve:
	$(PY) -m uvicorn transmobil.api.app:create_app --factory --host 0.0.0.0 --port 8000
dashboard:
	$(PY) -m streamlit run dashboard/app.py
agent-eval:  # 40 scénarios, modèle API puis modèle local -> docs/agent_eval.json
	$(PY) -m transmobil.agent.evaluate --provider claude --provider ollama
typecheck:
	mypy src/transmobil/conformal src/transmobil/agent
replay:
	$(PY) -m transmobil.replay --per-day 100
test:
	pytest -q
cov:
	pytest -q --cov=src/transmobil --cov-report=term-missing
lint:
	ruff check src tests
rapport:
	$(PY) docs/rapport/build_pdf.py
