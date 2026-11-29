"""Send one latest historical observation per station to the local prediction API."""

from __future__ import annotations

import argparse
import json
import urllib.request
from pathlib import Path

import pandas as pd


def latest_station_observations(data_path: Path) -> list[dict]:
    frame = pd.read_csv(data_path, parse_dates=["timestamp"])
    required = {
        "station_id",
        "timestamp",
        "capacity",
        "bikes_available",
        "temperature",
        "is_raining",
    }
    missing = required - set(frame.columns)
    if missing:
        raise ValueError(f"Colonnes manquantes dans {data_path}: {sorted(missing)}")
    if not isinstance(frame["timestamp"].dtype, pd.DatetimeTZDtype):
        raise ValueError(f"Les timestamps de {data_path} doivent avoir un fuseau horaire")

    latest = (
        frame.sort_values(["station_id", "timestamp"])
        .groupby("station_id", as_index=False)
        .tail(1)
        .sort_values("station_id")
    )
    return [
        {
            "station_id": int(row.station_id),
            "timestamp": row.timestamp.isoformat(),
            "capacity": int(row.capacity),
            "bikes_available": int(row.bikes_available),
            "temperature": float(row.temperature),
            "is_raining": bool(row.is_raining),
        }
        for row in latest.itertuples(index=False)
    ]


def main() -> None:
    parser = argparse.ArgumentParser(description="Génère un lot de prévisions Vélo'v locales.")
    parser.add_argument("--data", type=Path, default=Path("data/velov_history.csv"))
    parser.add_argument("--api-url", default="http://127.0.0.1:8000")
    args = parser.parse_args()

    if not args.api_url.startswith(("http://", "https://")):
        raise ValueError("--api-url doit utiliser http:// ou https://")

    items = latest_station_observations(args.data)
    request = urllib.request.Request(  # noqa: S310 (API URL limitée à http(s))
        f"{args.api_url.rstrip('/')}/v1/predict/batch",
        data=json.dumps({"items": items}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310 (schéma vérifié ci-dessus)
        result = json.load(response)

    predictions = result["predictions"]
    print(f"{len(predictions)} prédictions calculées depuis {args.data}:")
    for prediction in predictions:
        print(
            f"station {prediction['station_id']}: "
            f"{prediction['predicted_bikes']:.1f} vélos à H+1 "
            f"(modèle {prediction['model_version']})"
        )
    print("Les métriques Prometheus seront visibles dans Grafana après le prochain scrape.")


if __name__ == "__main__":
    main()
