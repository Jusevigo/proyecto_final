from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import ks_2samp

from api.auditoria import abrir_conexion


FEATURE = "VOL_HIST_20"
RUN_ID = "a8e534f4bdb442e784182ef2aa660bf8"
ESCENARIOS = ("original_v1", "deriva_vol_hist_20_x2")
UMBRAL_PSI = 0.25
DIRECTORIO = Path("salidas") / "monitoreo"
REFERENCIA = DIRECTORIO / "referencia_entrenamiento.csv"
SALIDA = DIRECTORIO / "deriva_lote8_vol_hist_20.csv"

SQL_LOTE = """
    SELECT
        FECHA_SESION,
        ENTRADA:"_simulacion":"escenario"::STRING,
        ENTRADA:"caracteristicas":"VOL_HIST_20"::DOUBLE
    FROM PSET2_DB.OBT.PREDICCIONES
    WHERE ENTRADA:"_simulacion":"lote"::NUMBER = 8
      AND ENTRADA:"_simulacion":"escenario"::STRING IN (%s, %s)
      AND SIMBOLO = 'AAPL'
      AND VERSION_MODELO = 1
      AND RUN_ID = %s
    ORDER BY FECHA_SESION
"""


def proporciones(valores, bordes):
    conteos, _ = np.histogram(valores, bins=bordes)
    # Suavizado fijo para que los intervalos vacios tengan proporcion positiva.
    suavizados = conteos + 0.5
    return suavizados / suavizados.sum()


def main():
    entrenamiento = pd.read_csv(REFERENCIA, usecols=[FEATURE])[FEATURE].to_numpy(
        dtype=float
    )
    if len(entrenamiento) != 3212 or not np.isfinite(entrenamiento).all():
        raise ValueError("Se esperaban 3212 valores finitos en la referencia.")

    cortes = np.unique(np.quantile(entrenamiento, np.arange(1, 10) / 10))
    bordes = np.r_[-np.inf, cortes, np.inf]
    proporcion_referencia = proporciones(entrenamiento, bordes)

    with abrir_conexion() as conexion, conexion.cursor() as cursor:
        cursor.execute(SQL_LOTE, (*ESCENARIOS, RUN_ID))
        filas = cursor.fetchall()

    datos = pd.DataFrame(filas, columns=["fecha_sesion", "escenario", FEATURE])
    pares = datos.pivot(index="fecha_sesion", columns="escenario", values=FEATURE)
    pares = pares.reindex(columns=list(ESCENARIOS))
    if len(pares) != 100 or not np.isfinite(pares.to_numpy(dtype=float)).all():
        raise ValueError("Se esperaban 100 sesiones validas en ambos escenarios.")

    resultados = []
    for escenario in ESCENARIOS:
        observado = pares[escenario].to_numpy(dtype=float)
        proporcion_lote = proporciones(observado, bordes)
        psi = float(np.sum(
            (proporcion_lote - proporcion_referencia)
            * np.log(proporcion_lote / proporcion_referencia)
        ))
        ks = ks_2samp(entrenamiento, observado, alternative="two-sided")
        resultados.append({
            "lote": 8,
            "escenario": escenario,
            "feature": FEATURE,
            "n_referencia": len(entrenamiento),
            "n_lote": len(observado),
            "intervalos_psi": len(bordes) - 1,
            "psi": psi,
            "ks_d": float(ks.statistic),
            "ks_p_valor": float(ks.pvalue),
            "umbral_psi": UMBRAL_PSI,
            "alerta_psi": psi > UMBRAL_PSI,
        })

    resumen = pd.DataFrame(resultados)
    resumen.to_csv(SALIDA, index=False)
    print(resumen.to_string(index=False))
    print(f"\nResultado guardado en: {SALIDA.resolve()}")


if __name__ == "__main__":
    main()