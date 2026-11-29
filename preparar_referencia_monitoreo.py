import math
from pathlib import Path

import numpy as np
import pandas as pd

from api.esquemas import CaracteristicasPrediccion
from preparar_lotes import HORIZONTE, INICIO_HOLDOUT, leer_obt
from src.features import construir_features


FIN_ENTRENAMIENTO = pd.Timestamp("2023-06-30")
FILAS_ESPERADAS = 3212
P80_REGISTRADO = 2.1071866691592733
ARCHIVO_SALIDA = Path("salidas") / "monitoreo" / "referencia_entrenamiento.csv"


def main():
    features = construir_features(leer_obt()).sort_index()
    features.index.name = "fecha_sesion"

    volatilidad_futura = (
        features["RET_LAG_0"]
        .rolling(HORIZONTE, min_periods=HORIZONTE)
        .std(ddof=1)
        .shift(-HORIZONTE)
    )
    fecha_disponibilidad = features.index.to_series().shift(-HORIZONTE)

    columnas = list(CaracteristicasPrediccion.model_fields)
    caracteristicas = features[columnas]
    filas_finitas = np.isfinite(
        caracteristicas.to_numpy(dtype=float)
    ).all(axis=1)

    mascara = (
        (features.index <= FIN_ENTRENAMIENTO)
        & fecha_disponibilidad.lt(pd.Timestamp(INICIO_HOLDOUT))
        & volatilidad_futura.notna()
        & filas_finitas
    )
    referencia = caracteristicas.loc[mascara].copy()
    if referencia.empty:
        raise ValueError("No se encontraron sesiones validas de entrenamiento.")

    p80 = float(volatilidad_futura.loc[referencia.index].quantile(0.80))

    print(f"Sesiones de entrenamiento: {len(referencia)}")
    print(f"Primera sesion: {referencia.index.min().date()}")
    print(f"Ultima sesion: {referencia.index.max().date()}")
    print(
        "Ultima fecha de disponibilidad de etiqueta: "
        f"{fecha_disponibilidad.loc[referencia.index].max().date()}"
    )
    print(f"P80 reconstruido: {p80:.16g}")
    print(f"P80 registrado:   {P80_REGISTRADO:.16g}")

    if len(referencia) != FILAS_ESPERADAS:
        raise ValueError(f"Se esperaban {FILAS_ESPERADAS} sesiones.")
    if referencia.index.max() != FIN_ENTRENAMIENTO:
        raise ValueError("La ultima sesion no coincide con el corte de entrenamiento.")
    if not math.isclose(p80, P80_REGISTRADO, rel_tol=1e-9, abs_tol=0.0):
        diferencia = abs(p80 - P80_REGISTRADO)
        print(
            "AVISO: el P80 reconstruido difiere del registrado "
            f"en {diferencia:.10g}. "
            "Se guarda la referencia reconstruida de caracteristicas. "
            "Para evaluar las etiquetas se conserva el P80 de MLflow."
        )

    referencia["MES"] = referencia["MES"].astype("int32")
    ARCHIVO_SALIDA.parent.mkdir(parents=True, exist_ok=True)
    referencia.to_csv(ARCHIVO_SALIDA)
    print(f"Referencia guardada en: {ARCHIVO_SALIDA.resolve()}")


if __name__ == "__main__":
    main()