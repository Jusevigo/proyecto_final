import json

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier

from api.auditoria import abrir_conexion
from comparar_negocio_lote8 import COSTO_BPS, evaluar_politica
from evaluar_challenger_lote8 import (
    ARCHIVO_ENTRENAMIENTO,
    DIRECTORIO,
    FEATURES,
    RUN_ID_CHAMPION,
)
from preparar_lotes import leer_obt
from src.pipeline import crear_pipeline


PLIEGUES = (3, 4, 5, 6, 7)
SALIDA = DIRECTORIO / "promocion_por_pliegue.csv"

SQL_PLIEGUES = """
    WITH cierres AS (
        SELECT
            LOTE,
            MIN(FECHA_SESION) AS INICIO,
            MAX(FECHA_SESION) AS CIERRE
        FROM PSET2_DB.OBT.LOTES_ENTRADAS
        WHERE SIMBOLO = 'AAPL' AND LOTE BETWEEN 3 AND 7
        GROUP BY LOTE
    )
    SELECT
        c.LOTE,
        c.INICIO,
        c.CIERRE,
        p.FECHA_SESION,
        TO_JSON(p.ENTRADA:"caracteristicas"),
        p.SALIDA:"probabilidad"::DOUBLE
    FROM cierres c
    JOIN PSET2_DB.OBT.PREDICCIONES p
      ON p.ENTRADA:"_simulacion":"lote"::NUMBER = c.LOTE
     AND p.FECHA_SESION BETWEEN c.INICIO AND c.CIERRE
    JOIN PSET2_DB.OBT.LOTES_ETIQUETAS e
      ON e.LOTE = c.LOTE
     AND e.FECHA_SESION = p.FECHA_SESION
     AND e.FECHA_DISPONIBILIDAD <= c.CIERRE
    WHERE p.ENTRADA:"_simulacion":"escenario"::STRING = 'original_v1'
      AND p.SIMBOLO = 'AAPL'
      AND p.VERSION_MODELO = 1
      AND p.RUN_ID = %s
      AND e.VOLATILIDAD_FUTURA_5 IS NOT NULL
    ORDER BY c.LOTE, p.FECHA_SESION
"""


def cargar_pliegues():
    with abrir_conexion() as conexion, conexion.cursor() as cursor:
        cursor.execute(SQL_PLIEGUES, (RUN_ID_CHAMPION,))
        filas = cursor.fetchall()

    datos = pd.DataFrame(
        filas,
        columns=[
            "lote",
            "inicio",
            "cierre",
            "fecha_sesion",
            "caracteristicas",
            "probabilidad_champion",
        ],
    )
    for columna in ("inicio", "cierre", "fecha_sesion"):
        datos[columna] = pd.to_datetime(datos[columna])

    if tuple(sorted(datos["lote"].unique())) != PLIEGUES:
        raise ValueError("Falta al menos uno de los cinco pliegues esperados.")
    if datos.duplicated(["lote", "fecha_sesion"]).any():
        raise ValueError("Hay sesiones duplicadas en los pliegues.")
    if not np.isfinite(datos["probabilidad_champion"].to_numpy(dtype=float)).all():
        raise ValueError("Hay probabilidades del champion faltantes o invalidas.")

    return datos


def ajustar_pliegue(entrenamiento, inicio):
    elegibles = entrenamiento.loc[
        entrenamiento["fecha_sesion"].lt(inicio)
        & entrenamiento["fecha_disponibilidad"].lt(inicio)
    ]
    if set(elegibles["target"]) != {0, 1}:
        raise ValueError(f"El ajuste anterior a {inicio.date()} requiere ambas clases.")

    modelo = RandomForestClassifier(
        n_estimators=100,
        criterion="gini",
        max_depth=None,
        min_samples_split=2,
        min_samples_leaf=1,
        max_features="sqrt",
        bootstrap=True,
        random_state=42,
    )
    numericas = [columna for columna in FEATURES if columna != "MES"]
    pipeline = crear_pipeline(modelo, numericas)
    pipeline.fit(
        elegibles[FEATURES].astype({"MES": "int32"}),
        elegibles["target"],
    )
    return pipeline, len(elegibles), elegibles["fecha_disponibilidad"].max()


def main():
    entrenamiento = pd.read_csv(
        ARCHIVO_ENTRENAMIENTO,
        parse_dates=["fecha_sesion", "fecha_disponibilidad"],
    )
    pliegues = cargar_pliegues()

    obt = leer_obt().sort_values("TRADE_DATE").set_index("TRADE_DATE")
    precios = obt["ADJ_CLOSE_PRICE"].astype(float)
    retorno_siguiente = precios.pct_change(fill_method=None).shift(-1)
    fecha_siguiente = precios.index.to_series().shift(-1)

    resultados = []

    for lote, datos in pliegues.groupby("lote", sort=True):
        datos = datos.sort_values("fecha_sesion").set_index("fecha_sesion")
        inicio = datos["inicio"].iloc[0]
        cierre = datos["cierre"].iloc[0]
        esperadas = 96 if lote <= 5 else 95

        if len(datos) != esperadas:
            raise ValueError(f"Lote {lote}: se esperaban {esperadas} sesiones.")

        retornos = retorno_siguiente.reindex(datos.index)
        siguientes = fecha_siguiente.reindex(datos.index)
        if (
            not np.isfinite(retornos.to_numpy()).all()
            or siguientes.isna().any()
            or siguientes.gt(cierre).any()
        ):
            raise ValueError(f"Lote {lote}: retornos faltantes o posteriores al cierre.")

        pipeline, n_entrenamiento, ultima_etiqueta = ajustar_pliegue(
            entrenamiento, inicio
        )
        entradas = pd.DataFrame(
            [json.loads(valor) for valor in datos["caracteristicas"]],
            columns=FEATURES,
            index=datos.index,
        ).astype({"MES": "int32"})
        probabilidades = pd.Series(
            pipeline.predict_proba(entradas)[:, 1], index=datos.index
        )

        champion = evaluar_politica(
            datos["probabilidad_champion"].astype(float), retornos
        )
        challenger = evaluar_politica(probabilidades, retornos)

        resultados.append({
            "lote": lote,
            "inicio_validacion": inicio.date(),
            "cierre_validacion": cierre.date(),
            "ultima_etiqueta_entrenamiento": ultima_etiqueta.date(),
            "sesiones_entrenamiento": n_entrenamiento,
            "sesiones_evaluadas": len(datos),
            "costo_bps": COSTO_BPS,
            "alertas_champion": champion["alertas"],
            "alertas_challenger": challenger["alertas"],
            "capital_champion_usd": champion["capital_final_usd"],
            "capital_challenger_usd": challenger["capital_final_usd"],
            "mejora_challenger_usd": (
                challenger["capital_final_usd"] - champion["capital_final_usd"]
            ),
            "mdd_champion_pct": champion["mdd_pct"],
            "mdd_challenger_pct": challenger["mdd_pct"],
        })

    tabla = pd.DataFrame(resultados)
    SALIDA.parent.mkdir(parents=True, exist_ok=True)
    tabla.to_csv(SALIDA, index=False)

    mejoras = tabla["mejora_challenger_usd"]
    media = float(mejoras.mean())
    desviacion = float(mejoras.std(ddof=1))

    print(tabla.round(4).to_string(index=False))
    print(f"\nMejora media: USD {media:.4f}")
    print(f"Desviacion estandar muestral: USD {desviacion:.4f}")
    print(f"Cumple criterio de capital por pliegues: {media > desviacion}")
    print(f"Resultados: {SALIDA.resolve()}")
    return tabla


if __name__ == "__main__":
    main()