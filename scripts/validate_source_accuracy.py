import os
import sys
from pathlib import Path

import pandas as pd
import requests


PROJECT_ROOT = Path(__file__).resolve().parents[1]

sys.path.insert(0, str(PROJECT_ROOT))

from ingesta.ingesta import extract_data, SYMBOL


OUTPUT_DIR = PROJECT_ROOT / "docs" / "quality"

PRICE_TOLERANCE = 0.01
VOLUME_TOLERANCE_PCT = 1.0

PRICE_COLUMNS = ["OPEN", "HIGH", "LOW", "CLOSE"]
COMPARISON_COLUMNS = PRICE_COLUMNS + ["VOLUME"]


def extract_alpha_vantage():
    """Extrae precios diarios desde Alpha Vantage."""

    api_key = os.getenv("ALPHA_VANTAGE_API_KEY")

    if not api_key:
        raise ValueError(
            "No se encontro ALPHA_VANTAGE_API_KEY."
        )

    params = {
        "function": "TIME_SERIES_DAILY",
        "symbol": SYMBOL,
        "outputsize": "compact",
        "apikey": api_key,
    }

    response = requests.get(
        "https://www.alphavantage.co/query",
        params=params,
        timeout=30,
    )

    if response.status_code != 200:
        raise RuntimeError(
            f"Error HTTP de Alpha Vantage: "
            f"{response.status_code}"
        )

    payload = response.json()

    series = payload.get("Time Series (Daily)")

    if not series:
        raise ValueError(
            "Alpha Vantage no devolvio datos diarios. "
            "Revisar disponibilidad y limites de la API."
        )

    data = pd.DataFrame.from_dict(
        series,
        orient="index",
    )

    data = data.rename(columns={
        "1. open": "OPEN",
        "2. high": "HIGH",
        "3. low": "LOW",
        "4. close": "CLOSE",
        "5. volume": "VOLUME",
    })

    data = data.rename_axis("DATE").reset_index()

    data["DATE"] = pd.to_datetime(data["DATE"])

    for column in COMPARISON_COLUMNS:
        data[column] = pd.to_numeric(
            data[column],
            errors="raise",
        )

    return data.sort_values("DATE")


def compare_sources(yahoo, alpha):
    """Compara las variables OHLCV entre proveedores."""

    yahoo = yahoo.copy()
    alpha = alpha.copy()

    yahoo["DATE"] = pd.to_datetime(yahoo["DATE"])
    alpha["DATE"] = pd.to_datetime(alpha["DATE"])

    comparison = yahoo.merge(
        alpha,
        on="DATE",
        how="inner",
        suffixes=("_YAHOO", "_ALPHA"),
        validate="one_to_one",
    )

    if comparison.empty:
        raise ValueError(
            "No existen fechas coincidentes."
        )

    print("\n" + "=" * 60)
    print("VALIDACION DE PRECISION ENTRE PROVEEDORES")
    print("=" * 60)

    print(f"Registros Yahoo Finance: {len(yahoo)}")
    print(f"Registros Alpha Vantage: {len(alpha)}")
    print(f"Fechas coincidentes: {len(comparison)}")
    print(f"Fecha inicial: {comparison['DATE'].min().date()}")
    print(f"Fecha final: {comparison['DATE'].max().date()}")

    results = []

    for column in COMPARISON_COLUMNS:

        yahoo_values = comparison[f"{column}_YAHOO"]
        alpha_values = comparison[f"{column}_ALPHA"]

        valid = (
            yahoo_values.notna()
            & alpha_values.notna()
            & (alpha_values > 0)
        )

        absolute_error = (
            yahoo_values - alpha_values
        ).abs().where(valid)

        percentage_error = (
            absolute_error / alpha_values.where(valid)
        ) * 100

        comparison[f"{column}_ABS_ERROR"] = absolute_error
        comparison[f"{column}_PCT_ERROR"] = percentage_error

        if column == "VOLUME":
            within_tolerance = (
                percentage_error <= VOLUME_TOLERANCE_PCT
            )
        else:
            within_tolerance = (
                absolute_error <= PRICE_TOLERANCE + 1e-9
            )

        results.append({
            "VARIABLE": column,
            "OBSERVACIONES_VALIDAS": int(valid.sum()),
            "OBSERVACIONES_NO_EVALUABLES": int((~valid).sum()),
            "MAE": absolute_error.mean(),
            "MAPE_PCT": percentage_error.mean(),
            "MAX_ABS_ERROR": absolute_error.max(),
            "COINCIDENCIA_PCT": (
                within_tolerance[valid].mean() * 100
            ),
        })

    summary = pd.DataFrame(results)

    print("\nRESUMEN DE PRECISION")
    print(summary.round(4).to_string(index=False))

    return comparison, summary


def main():

    yahoo = extract_data()
    alpha = extract_alpha_vantage()

    comparison, summary = compare_sources(
        yahoo,
        alpha,
    )

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    comparison.to_csv(
        OUTPUT_DIR / "source_comparison.csv",
        index=False,
    )

    summary.to_csv(
        OUTPUT_DIR / "source_accuracy_summary.csv",
        index=False,
    )

    print(f"\nResultados guardados en: {OUTPUT_DIR}")


if __name__ == "__main__":
    main()