FROM python:3.13-slim
# libgomp1 : requis par LightGBM (calcul parallèle CPU, pas de GPU)
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY pyproject.toml Makefile ./
COPY config ./config
COPY src ./src
COPY docker ./docker
COPY dashboard ./dashboard
COPY .streamlit ./.streamlit
COPY web ./web
COPY docs/best_params_lgbm.json ./docs/best_params_lgbm.json
ENV PYTHONPATH=/app/src PYTHONUNBUFFERED=1
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "transmobil.api.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
