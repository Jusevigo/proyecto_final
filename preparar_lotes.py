from pathlib import Path

import numpy as np
import pandas as pd

from api.auditoria import abrir_conexion
from src.features import construir_features


INICIO_HOLDOUT = "2023-07-11"
CORTE_OBT = "2026-09-30"
HORIZONTE = 5
NUM_LOTES = 8
DIRECTORIO_SALIDA = Path("salidas") / "lotes"

SQL_OBT = """
    SELECT TRADE_DATE, OPEN_PRICE, HIGH_PRICE, LOW_PRICE,
           CLOSE_PRICE, ADJ_CLOSE_PRICE, VOLUME
    FROM PSET2_DB.OBT.AAPL_DAILY_OBT
    WHERE SYMBOL = 'AAPL' AND TRADE_DATE <= TO_DATE(%s)
    ORDER BY TRADE_DATE
"""


def leer_obt():
    with abrir_conexion() as conexion:
        with conexion.cursor() as cursor:
            cursor.execute(SQL_OBT, (CORTE_OBT,))
            obt = cursor.fetch_pandas_all()

    if obt is None or obt.empty:
        raise ValueError("La consulta no devolvió sesiones de AAPL.")

    obt["TRADE_DATE"] = pd.to_datetime(obt["TRADE_DATE"])
    if obt["TRADE_DATE"].isna().any() or not obt["TRADE_DATE"].is_unique:
        raise ValueError("La OBT contiene fechas nulas o duplicadas.")

    return obt


def main():
    features = construir_features(leer_obt()).sort_index()
    features.index.name = "fecha_sesion"

    # En la fila t, la ventana desplazada contiene los retornos de t+1 a t+5.
    volatilidad_futura = (
        features["RET_LAG_0"]
        .rolling(HORIZONTE, min_periods=HORIZONTE)
        .std(ddof=1)
        .shift(-HORIZONTE)
    )
    disponibilidad = features.index.to_series().shift(-HORIZONTE)

    fechas_holdout = features.index >= pd.Timestamp(INICIO_HOLDOUT)
    filas_evaluables = fechas_holdout & volatilidad_futura.notna()
    entradas = features.loc[filas_evaluables].copy()

    if len(entradas) < NUM_LOTES:
        raise ValueError("No hay suficientes sesiones para formar ocho lotes.")
    if not np.isfinite(entradas.to_numpy(dtype=float)).all():
        raise ValueError("Hay características faltantes o infinitas en el hold-out.")

    posiciones_por_lote = np.array_split(np.arange(len(entradas)), NUM_LOTES)
    ids_lote = np.repeat(
        np.arange(1, NUM_LOTES + 1),
        [len(posiciones) for posiciones in posiciones_por_lote],
    )
    entradas.insert(0, "lote", ids_lote)
    entradas.insert(1, "simbolo", "AAPL")

    etiquetas = entradas[["lote"]].copy()
    etiquetas["volatilidad_futura_5"] = volatilidad_futura.loc[entradas.index]
    etiquetas["fecha_disponibilidad"] = disponibilidad.loc[entradas.index]

    DIRECTORIO_SALIDA.mkdir(parents=True, exist_ok=True)
    entradas.to_csv(DIRECTORIO_SALIDA / "entradas.csv")
    etiquetas.to_csv(DIRECTORIO_SALIDA / "etiquetas.csv")

    resumen = (
        entradas.reset_index()
        .groupby("lote")["fecha_sesion"]
        .agg(inicio="min", fin="max", sesiones="size")
    )
    print(resumen.to_string())
    print(f"\nTotal de sesiones evaluables: {len(entradas)}")
    print(f"Archivos generados en: {DIRECTORIO_SALIDA.resolve()}")


if __name__ == "__main__":
    main()