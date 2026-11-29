"""API de serving du modèle Vélo'v.

Endpoints :
    GET  /health            liveness : le process répond (ne dépend pas du modèle)
    GET  /ready             readiness : le modèle est chargé, on peut recevoir du trafic
    GET  /v1/model          métadonnées du modèle servi
    POST /v1/predict        une prédiction
    POST /v1/predict/batch  jusqu'à 1000 prédictions

Horodatage : les timestamps entrants doivent porter un fuseau ; ils sont normalisés en UTC
(voir schemas.py) et les réponses sont en UTC.

Configuration (variables d'environnement, jamais en dur dans le code) :
    MODEL_DIR     dossier contenant model.joblib et metadata.json (défaut : models)
    DATABASE_URL  optionnel ; si défini, chaque prédiction est journalisée (S2)

Lancement :
    uvicorn velov.api.main:app --host 0.0.0.0 --port 8000
"""

from __future__ import annotations

import json
import logging
import os
import time
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from fastapi import FastAPI, HTTPException, Request
from prometheus_client import Gauge
from prometheus_fastapi_instrumentator import Instrumentator

from velov.api import storage
from velov.api.schemas import (
    BatchPredictionRequest,
    BatchPredictionResponse,
    PredictionRequest,
    PredictionResponse,
)
from velov.features import FEATURES, add_features
from velov.train import METADATA_FILENAME, sha256_of

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger("velov.api")

# État du service, rempli au démarrage.
STATE: dict = {"model": None, "metadata": None, "engine": None}


def load_model(model_dir: Path) -> tuple[object, dict]:
    """Charge le modèle APRÈS avoir vérifié son empreinte.

    joblib/pickle exécute du code au chargement : on ne charge qu'un artefact dont
    l'empreinte correspond à celle enregistrée à l'entraînement.
    """
    metadata_path = model_dir / METADATA_FILENAME
    if not metadata_path.exists():
        raise FileNotFoundError(f"{metadata_path} introuvable")
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    model_path = model_dir / metadata["artifact"]["file"]
    actual = sha256_of(model_path)
    if actual != metadata["artifact"]["sha256"]:
        raise RuntimeError(f"Empreinte invalide pour {model_path} : artefact modifié ou corrompu")
    return joblib.load(model_path), metadata


@asynccontextmanager
async def lifespan(app: FastAPI):
    model_dir = Path(os.getenv("MODEL_DIR", "models"))
    try:
        STATE["model"], STATE["metadata"] = load_model(model_dir)
        MODEL_INFO.labels(model_version=STATE["metadata"]["model_version"]).set(1)
        logger.info("Modèle %s chargé depuis %s", STATE["metadata"]["model_version"], model_dir)
    except Exception:
        # Le process démarre quand même : /health répond, /ready signale le problème.
        logger.exception("Échec du chargement du modèle depuis %s", model_dir)

    database_url = os.getenv("DATABASE_URL")
    if database_url:
        try:
            STATE["engine"] = storage.init(database_url)
            logger.info("Journalisation des prédictions activée")
        except Exception:
            logger.exception("Base de données indisponible : journalisation désactivée")
    yield
    STATE.update(model=None, metadata=None, engine=None)


app = FastAPI(
    title="Vélo'v availability API",
    version="1.0.0",
    description="Prédit le nombre de vélos disponibles dans 1 h, par station.",
    lifespan=lifespan,
)

MODEL_INFO = Gauge("velov_model_info", "Modèle servi", ["model_version"])
PREDICTED_BIKES = Gauge(
    "velov_predicted_bikes",
    "Nombre de vélos disponibles prédit à H+1",
    ["station_id", "model_version"],
)
OBSERVED_BIKES = Gauge(
    "velov_observed_bikes",
    "Nombre de vélos disponibles dans l'observation utilisée",
    ["station_id", "model_version"],
)
PREDICTION_INPUT_TIMESTAMP = Gauge(
    "velov_prediction_input_timestamp_seconds",
    "Horodatage Unix de l'observation utilisée pour la prédiction",
    ["station_id", "model_version"],
)

Instrumentator(excluded_handlers=["/metrics"]).instrument(
    app,
    latency_lowr_buckets=(0.01, 0.025, 0.05, 0.1, 0.2, 0.5, 1),
).expose(app, include_in_schema=False)


@app.middleware("http")
async def add_process_time(request: Request, call_next):
    start = time.perf_counter()
    response = await call_next(request)
    response.headers["X-Process-Time-Ms"] = f"{(time.perf_counter() - start) * 1000:.2f}"
    return response


@app.get("/health", tags=["ops"])
def health() -> dict:
    return {"status": "ok"}


@app.get("/ready", tags=["ops"])
def ready() -> dict:
    if STATE["model"] is None:
        raise HTTPException(status_code=503, detail="Modèle non chargé")
    return {"status": "ready", "model_version": STATE["metadata"]["model_version"]}


@app.get("/v1/model", tags=["model"])
def model_info() -> dict:
    if STATE["metadata"] is None:
        raise HTTPException(status_code=503, detail="Modèle non chargé")
    return STATE["metadata"]


def _predict(items: list[PredictionRequest]) -> list[PredictionResponse]:
    if STATE["model"] is None:
        raise HTTPException(status_code=503, detail="Modèle non chargé")
    raw = pd.DataFrame([item.model_dump() for item in items])
    features = add_features(raw)[FEATURES]  # même fonction qu'à l'entraînement
    preds = np.clip(STATE["model"].predict(features), 0, raw["capacity"].to_numpy())
    version = STATE["metadata"]["model_version"]
    responses = [
        PredictionResponse(
            station_id=item.station_id,
            target_timestamp=item.timestamp + timedelta(hours=1),
            predicted_bikes=round(float(p), 2),
            model_version=version,
        )
        for item, p in zip(items, preds, strict=True)
    ]
    for item, response in zip(items, responses, strict=True):
        labels = {"station_id": str(item.station_id), "model_version": version}
        PREDICTED_BIKES.labels(**labels).set(response.predicted_bikes)
        OBSERVED_BIKES.labels(**labels).set(item.bikes_available)
        PREDICTION_INPUT_TIMESTAMP.labels(**labels).set(item.timestamp.timestamp())
    return responses


def _log(items: list[PredictionRequest], responses: list[PredictionResponse]) -> None:
    if STATE["engine"] is None:
        return
    try:
        storage.log_predictions(STATE["engine"], items, responses)
    except Exception:
        # La journalisation ne doit jamais faire échouer une prédiction.
        logger.exception("Échec de la journalisation des prédictions")


@app.post("/v1/predict", response_model=PredictionResponse, tags=["model"])
def predict(payload: PredictionRequest) -> PredictionResponse:
    response = _predict([payload])
    _log([payload], response)
    return response[0]


@app.post("/v1/predict/batch", response_model=BatchPredictionResponse, tags=["model"])
def predict_batch(payload: BatchPredictionRequest) -> BatchPredictionResponse:
    responses = _predict(payload.items)
    _log(payload.items, responses)
    return BatchPredictionResponse(predictions=responses)
