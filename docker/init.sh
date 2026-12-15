#!/bin/sh
# Prépare tout ce que l'API attend, sans refaire ce qui existe déjà (volumes ./data et ./models).
set -e
if [ ! -f data/raw/transmobil_trips_2025_01_09.parquet ] && [ ! -f data/raw/transmobil_trips_2025_01_09.csv ]; then
  echo "ERREUR : placer le jeu de données fourni dans data/raw/ (voir README)"; exit 1
fi
[ -f data/sim/trips_2025.parquet ] || python -m transmobil.data.simulator --out data/sim/trips_2025.parquet
[ -f models/calibration.joblib ] || python -m transmobil.pipeline all --no-tests
echo "Modèles prêts."
