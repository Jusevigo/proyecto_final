import json
from pathlib import Path
from time import perf_counter

import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import roc_auc_score

from api.auditoria import abrir_conexion
from api.esquemas import CaracteristicasPrediccion
from src.pipeline import crear_pipeline


DIRECTORIO = Path("salidas") / "reentrenamiento"
ARCHIVO_ENTRENAMIENTO = DIRECTORIO / "entrenamiento_lote8.csv"
ARCHIVO_RESULTADOS = DIRECTORIO / "comparacion_lote8.csv"

INICIO_LOTE_8 = pd.Timestamp("2026-05-01")
CORTE = "2026-09-23"
P80 = 2.1071866691592733
UMBRAL_ALERTA = 0.90
RUN_ID_CHAMPION = "a8e534f4bdb442e784182ef2aa660bf8"
ESCENARIOS = ("original_v1", "deriva_vol_hist_20_x2")
FEATURES = list(CaracteristicasPrediccion.model_fields)

SQL_EVALUACION = """
    SELECT
        p.ENTRADA:"_simulacion":"escenario"::STRING AS ESCENARIO,
        p.FECHA_SESION,
        TO_JSON(p.ENTRADA:"caracteristicas"),
        p.SALIDA:"probabilidad"::DOUBLE,
        e.VOLATILIDAD_FUTURA_5::DOUBLE
    FROM PSET2_DB.OBT.PREDICCIONES p
    JOIN PSET2_DB.OBT.LOTES_ETIQUETAS e
      ON e.LOTE = 8
     AND e.FECHA_SESION = p.FECHA_SESION
    WHERE p.ENTRADA:"_simulacion":"lote"::NUMBER = 8
      AND p.ENTRADA:"_simulacion":"escenario"::STRING IN (%s, %s)
      AND p.SIMBOLO = 'AAPL'
      AND p.VERSION_MODELO = 1
      AND p.RUN_ID = %s
      AND p.FECHA_SESION <= TO_DATE(%s)
      AND e.FECHA_DISPONIBILIDAD <= TO_DATE(%s)
      AND e.VOLATILIDAD_FUTURA_5 IS NOT NULL
    ORDER BY 1, 2
"""


def ajustar_challenger():
    entrenamiento = pd.read_csv(
        ARCHIVO_ENTRENAMIENTO,
        parse_dates=["fecha_sesion", "fecha_disponibilidad"],
    )

    for campo in ("fecha_sesion", "fecha_disponibilidad"):
        fechas = entrenamiento[campo]
        if fechas.isna().any() or fechas.ge(INICIO_LOTE_8).any():
            raise ValueError(f"Hay fechas invalidas o fuera de la ventana en {campo}.")

    if len(entrenamiento) != 3917 or not entrenamiento["fecha_sesion"].is_unique:
        raise ValueError("Se esperaban 3917 sesiones unicas de entrenamiento.")
    if set(entrenamiento["target"]) != {0, 1}:
        raise ValueError("El entrenamiento debe contener ambas clases.")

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
    entradas = entrenamiento[FEATURES].astype({"MES": "int32"})

    inicio = perf_counter()
    pipeline.fit(entradas, entrenamiento["target"])
    print(f"Segundos de ajuste: {perf_counter() - inicio:.2f}")
    return pipeline


def leer_evaluacion():
    with abrir_conexion() as conexion, conexion.cursor() as cursor:
        cursor.execute(
            SQL_EVALUACION,
            (*ESCENARIOS, RUN_ID_CHAMPION, CORTE, CORTE),
        )
        filas = cursor.fetchall()

    evaluacion = pd.DataFrame(
        filas,
        columns=[
            "escenario",
            "fecha_sesion",
            "caracteristicas",
            "probabilidad_champion",
            "volatilidad_futura",
        ],
    )
    if evaluacion.duplicated(["escenario", "fecha_sesion"]).any():
        raise ValueError("Hay sesiones de evaluacion duplicadas.")
    if evaluacion["probabilidad_champion"].isna().any():
        raise ValueError("Hay predicciones del champion sin probabilidad.")

    return evaluacion


def comparar(pipeline, evaluacion):
    resultados = []
    fechas_referencia = None

    for escenario in ESCENARIOS:
        lote = evaluacion.loc[evaluacion["escenario"].eq(escenario)]
        fechas = tuple(lote["fecha_sesion"])
        if len(fechas) != 95:
            raise ValueError(f"Se esperaban 95 sesiones etiquetadas para {escenario}.")
        if fechas_referencia is None:
            fechas_referencia = fechas
        elif fechas != fechas_referencia:
            raise ValueError("Los escenarios deben contener las mismas sesiones.")

        target = lote["volatilidad_futura"].gt(P80)
        if target.nunique() != 2:
            raise ValueError(f"ROC-AUC indefinido para {escenario}.")

        entradas = pd.DataFrame(
            [json.loads(valor) for valor in lote["caracteristicas"]],
            columns=FEATURES,
        ).astype({"MES": "int32"})

        prob_champion = lote["probabilidad_champion"].to_numpy(dtype=float)
        prob_challenger = pipeline.predict_proba(entradas)[:, 1]
        auc_champion = float(roc_auc_score(target, prob_champion))
        auc_challenger = float(roc_auc_score(target, prob_challenger))

        resultados.append({
            "escenario": escenario,
            "sesiones_evaluadas": len(lote),
            "clase_alta": int(target.sum()),
            "roc_auc_champion": auc_champion,
            "roc_auc_challenger": auc_challenger,
            "diferencia_roc_auc": auc_challenger - auc_champion,
            "alertas_champion": int((prob_champion >= UMBRAL_ALERTA).sum()),
            "alertas_challenger_mismo_umbral": int(
                (prob_challenger >= UMBRAL_ALERTA).sum()
            ),
        })

    return pd.DataFrame(resultados)


def main():
    evaluacion = leer_evaluacion()
    pipeline = ajustar_challenger()
    resultados = comparar(pipeline, evaluacion)
    resultados.to_csv(ARCHIVO_RESULTADOS, index=False)
    print(resultados.to_string(index=False))
    print(f"Resultados: {ARCHIVO_RESULTADOS.resolve()}")


if __name__ == "__main__":
    main()