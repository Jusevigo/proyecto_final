from pathlib import Path

import numpy as np
import pandas as pd

from api.esquemas import CaracteristicasPrediccion
from preparar_lotes import HORIZONTE, leer_obt
from src.features import construir_features


INICIO_LOTE_EVALUACION = pd.Timestamp("2026-05-01")
P80_CHAMPION = 2.1071866691592733
SALIDA = Path("salidas") / "reentrenamiento" / "entrenamiento_lote8.csv"


def main():
    features = construir_features(leer_obt()).sort_index()
    features.index.name = "fecha_sesion"

    volatilidad_futura = (
        features["RET_LAG_0"]
        .rolling(HORIZONTE, min_periods=HORIZONTE)
        .std(ddof=1)
        .shift(-HORIZONTE)
    )
    disponibilidad = features.index.to_series().shift(-HORIZONTE)

    columnas = list(CaracteristicasPrediccion.model_fields)
    caracteristicas = features[columnas]
    finitas = np.isfinite(caracteristicas.to_numpy(dtype=float)).all(axis=1)

    elegibles = (
        (features.index < INICIO_LOTE_EVALUACION)
        & disponibilidad.lt(INICIO_LOTE_EVALUACION)
        & volatilidad_futura.notna()
        & finitas
    )

    entrenamiento = caracteristicas.loc[elegibles].copy()
    if entrenamiento.empty or not entrenamiento.index.is_unique:
        raise ValueError("La ventana de entrenamiento esta vacia o tiene duplicados.")

    entrenamiento["MES"] = entrenamiento["MES"].astype("int32")
    entrenamiento["fecha_disponibilidad"] = disponibilidad.loc[entrenamiento.index]
    entrenamiento["target"] = (
        volatilidad_futura.loc[entrenamiento.index] > P80_CHAMPION
    ).astype("int8")

    if entrenamiento["target"].nunique() != 2:
        raise ValueError("El conjunto de entrenamiento debe contener las dos clases.")

    SALIDA.parent.mkdir(parents=True, exist_ok=True)
    entrenamiento.to_csv(SALIDA)

    print(f"Sesiones de entrenamiento: {len(entrenamiento)}")
    print(f"Primera sesion: {entrenamiento.index.min().date()}")
    print(f"Ultima sesion: {entrenamiento.index.max().date()}")
    print(
        "Ultima etiqueta disponible: "
        f"{entrenamiento['fecha_disponibilidad'].max().date()}"
    )
    print(f"Inicio del lote reservado: {INICIO_LOTE_EVALUACION.date()}")
    print(f"Clase alta: {int(entrenamiento['target'].sum())}")
    print(f"Clase no alta: {int(entrenamiento['target'].eq(0).sum())}")
    print(f"Archivo: {SALIDA.resolve()}")


if __name__ == "__main__":
    main()