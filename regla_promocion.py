import json
from pathlib import Path

import numpy as np
import pandas as pd


DIRECTORIO = Path("salidas") / "reentrenamiento"
PLIEGUES_ESPERADOS = [3, 4, 5, 6, 7]


def evaluar_elegibilidad(pliegues, negocio_reservado):
    if sorted(pliegues["lote"].tolist()) != PLIEGUES_ESPERADOS:
        raise ValueError("Se requiere una fila por cada pliegue de los lotes 3 a 7.")

    mejoras = pliegues["mejora_challenger_usd"].to_numpy(dtype=float)
    if not np.isfinite(mejoras).all():
        raise ValueError("Hay diferencias de capital faltantes o invalidas.")

    original = negocio_reservado.loc[
        negocio_reservado["escenario"].eq("original_v1")
    ]
    if len(original) != 1 or original.iloc[0]["sesiones"] != 95:
        raise ValueError("Se requiere el resultado original de las 95 sesiones del lote 8.")

    fila = original.iloc[0]
    costos = pliegues["costo_bps"].to_numpy(dtype=float)
    if not np.isfinite(costos).all() or not np.all(costos == float(fila["costo_bps"])):
        raise ValueError("Los pliegues y el lote reservado deben usar el mismo costo.")

    mdd_champion = float(fila["mdd_champion_pct"])
    mdd_challenger = float(fila["mdd_challenger_pct"])
    if not np.isfinite([mdd_champion, mdd_challenger]).all():
        raise ValueError("El drawdown del lote reservado no es evaluable.")

    media = float(mejoras.mean())
    desviacion = float(mejoras.std(ddof=1))
    cumple_capital = media > desviacion
    cumple_drawdown = mdd_challenger <= mdd_champion

    motivos = []
    if not cumple_capital:
        motivos.append("La mejora media de capital no supera una desviacion estandar.")
    if not cumple_drawdown:
        motivos.append("El drawdown del challenger supera al del champion en el lote reservado.")

    return {
        "elegible": cumple_capital and cumple_drawdown,
        "cumple_capital": cumple_capital,
        "cumple_drawdown": cumple_drawdown,
        "mejora_media_usd": media,
        "desviacion_mejora_usd": desviacion,
        "mdd_champion_pct": mdd_champion,
        "mdd_challenger_pct": mdd_challenger,
        "motivos": motivos,
    }


if __name__ == "__main__":
    resultado = evaluar_elegibilidad(
        pd.read_csv(DIRECTORIO / "promocion_por_pliegue.csv"),
        pd.read_csv(DIRECTORIO / "comparacion_negocio_lote8.csv"),
    )
    print(json.dumps(resultado, indent=2, allow_nan=False))