import json
import logging
from datetime import date
from typing import Annotated, Literal

import numpy as np
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from scipy.stats import chi2_contingency, ks_2samp
from sklearn.metrics import roc_auc_score

from api.auditoria import abrir_conexion
from api.esquemas import CaracteristicasPrediccion


router = APIRouter()
logger = logging.getLogger("uvicorn.error")

SIMBOLO = "AAPL"
VERSION = 1
RUN_ID = "a8e534f4bdb442e784182ef2aa660bf8"
P80 = 2.1071866691592733
UMBRAL_PSI = 0.25
MEDIA_CV = 0.7222067128252397
DE_CV = 0.048388878130016154
UMBRAL_AUC = MEDIA_CV - 2 * DE_CV


class SolicitudMonitoreo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lote: Annotated[int, Field(ge=1, le=8)]
    fecha_simulada: date
    escenario: Literal["original_v1", "deriva_vol_hist_20_x2"] = "original_v1"


SQL_REFERENCIA = """
    SELECT TO_JSON(CARACTERISTICAS)
    FROM PSET2_DB.OBT.REFERENCIA_MONITOREO
    WHERE RUN_ID = %s AND SIMBOLO = %s
    ORDER BY FECHA_SESION
"""

SQL_PREDICCIONES = """
    SELECT
        p.FECHA_SESION,
        TO_JSON(p.ENTRADA:"caracteristicas"),
        p.SALIDA:"probabilidad"::DOUBLE,
        e.VOLATILIDAD_FUTURA_5
    FROM PSET2_DB.OBT.PREDICCIONES p
    LEFT JOIN PSET2_DB.OBT.LOTES_ETIQUETAS e
      ON e.LOTE = %s
     AND e.FECHA_SESION = p.FECHA_SESION
     AND e.FECHA_DISPONIBILIDAD <= %s
    WHERE p.ENTRADA:"_simulacion":"lote"::NUMBER = %s
      AND p.ENTRADA:"_simulacion":"escenario"::STRING = %s
      AND p.FECHA_SESION <= %s
      AND p.SIMBOLO = %s
      AND p.VERSION_MODELO = %s
      AND p.RUN_ID = %s
    ORDER BY p.FECHA_SESION
"""


def proporciones(conteos):
    suavizados = np.asarray(conteos, dtype=float) + 0.5
    return suavizados / suavizados.sum()


def calcular_psi(conteos_referencia, conteos_lote):
    referencia = proporciones(conteos_referencia)
    lote = proporciones(conteos_lote)
    return float(np.sum((lote - referencia) * np.log(lote / referencia)))


def registrar_filas(cursor, tabla, identidad, filas):
    if not filas:
        return

    # Los nombres de tablas y columnas los define este módulo.
    columnas = tuple(filas[0])
    valores = ", ".join(
        f"f.VALUE:{columna.lower()} AS {columna}" for columna in columnas
    )
    coincidencia = " AND ".join(f"d.{columna} = o.{columna}" for columna in identidad)
    cambios = ", ".join(
        f"d.{columna} = o.{columna}"
        for columna in columnas
        if columna not in identidad
    )
    columnas_insert = ", ".join(columnas)
    valores_insert = ", ".join(f"o.{columna}" for columna in columnas)

    cursor.execute(
        f"""
        MERGE INTO PSET2_DB.OBT.{tabla} d
        USING (
            SELECT {valores}
            FROM TABLE(FLATTEN(INPUT => PARSE_JSON(%s))) f
        ) o
        ON {coincidencia}
        WHEN MATCHED THEN UPDATE SET {cambios}
        WHEN NOT MATCHED THEN INSERT ({columnas_insert})
        VALUES ({valores_insert})
        """,
        (
            json.dumps(
                [
                    {columna.lower(): valor for columna, valor in fila.items()}
                    for fila in filas
                ],
                allow_nan=False,
            ),
        ),
    )


def monitorear(solicitud):
    base = {
        "RUN_ID": RUN_ID,
        "VERSION_MODELO": VERSION,
        "SIMBOLO": SIMBOLO,
        "ESCENARIO": solicitud.escenario,
        "LOTE": solicitud.lote,
        "FECHA_SIMULADA": solicitud.fecha_simulada.isoformat(),
    }
    metricas = []
    alertas = []

    def agregar_metrica(tipo, nombre, feature, valor, n, umbral=None, detalle=None):
        metricas.append({
            **base,
            "TIPO_METRICA": tipo,
            "METRICA": nombre,
            "FEATURE": feature,
            "VALOR": valor,
            "UMBRAL": umbral,
            "N_OBSERVACIONES": n,
            "DETALLE": detalle,
        })

    def agregar_alerta(tipo, metrica, feature, valor, umbral, destinatario, accion):
        alertas.append({
            **base,
            "TIPO_ALERTA": tipo,
            "METRICA": metrica,
            "FEATURE": feature,
            "VALOR": valor,
            "UMBRAL": umbral,
            "SEVERIDAD": "alta",
            "DESTINATARIO": destinatario,
            "ACCION": accion,
        })

    with abrir_conexion() as conexion:
        conexion.autocommit(False)
        with conexion.cursor() as cursor:
            cursor.execute(SQL_REFERENCIA, (RUN_ID, SIMBOLO))
            referencia = [json.loads(fila[0]) for fila in cursor.fetchall()]
            if len(referencia) != 3212:
                raise RuntimeError("La referencia debe contener 3212 sesiones.")

            cursor.execute(
                SQL_PREDICCIONES,
                (
                    solicitud.lote,
                    solicitud.fecha_simulada,
                    solicitud.lote,
                    solicitud.escenario,
                    solicitud.fecha_simulada,
                    SIMBOLO,
                    VERSION,
                    RUN_ID,
                ),
            )
            filas = cursor.fetchall()
            if not filas:
                raise HTTPException(
                    status_code=404, detail="No hay predicciones para ese lote y corte."
                )
            if len({fila[0] for fila in filas}) != len(filas):
                raise RuntimeError("Hay sesiones duplicadas en el lote.")

            entradas = [json.loads(fila[1]) for fila in filas]
            resumen_volatilidad = None

            for feature in CaracteristicasPrediccion.model_fields:
                entrenamiento = np.asarray([fila[feature] for fila in referencia], dtype=float)
                observado = np.asarray([fila[feature] for fila in entradas], dtype=float)

                if feature == "MES":
                    categorias = np.arange(1, 13)
                    conteos_ref = np.array([(entrenamiento == m).sum() for m in categorias])
                    conteos_lote = np.array([(observado == m).sum() for m in categorias])
                    tabla = np.vstack((conteos_ref, conteos_lote))
                    presentes = tabla.sum(axis=0) > 0
                    if presentes.sum() >= 2:
                        chi = chi2_contingency(tabla[:, presentes], correction=False)
                        agregar_metrica(
                            "datos", "chi_cuadrado", feature, float(chi.statistic),
                            len(observado),
                            detalle={
                                "p_valor": float(chi.pvalue),
                                "frecuencia_esperada_minima": float(chi.expected_freq.min()),
                            },
                        )
                else:
                    cortes = np.unique(np.quantile(entrenamiento, np.arange(1, 10) / 10))
                    bordes = np.r_[-np.inf, cortes, np.inf]
                    conteos_ref = np.histogram(entrenamiento, bins=bordes)[0]
                    conteos_lote = np.histogram(observado, bins=bordes)[0]
                    ks = ks_2samp(entrenamiento, observado, alternative="two-sided")
                    agregar_metrica(
                        "datos", "ks_d", feature, float(ks.statistic), len(observado),
                        detalle={"p_valor": float(ks.pvalue)},
                    )

                psi = calcular_psi(conteos_ref, conteos_lote)
                agregar_metrica(
                    "datos", "psi", feature, psi, len(observado), UMBRAL_PSI,
                    detalle={"intervalos_o_categorias": len(conteos_ref), "suavizado": 0.5},
                )
                if feature == "VOL_HIST_20":
                    resumen_volatilidad = psi

                if psi > UMBRAL_PSI:
                    agregar_alerta(
                        "deriva_datos", "psi", feature, psi, UMBRAL_PSI,
                        "Equipo de datos", "Revisar la fuente y el cambio de distribución.",
                    )

            evaluables = [
                (float(volatilidad) > P80, probabilidad)
                for _, _, probabilidad, volatilidad in filas
                if volatilidad is not None and probabilidad is not None
            ]
            auc = None
            if len({clase for clase, _ in evaluables}) == 2:
                clases, probabilidades = zip(*evaluables)
                auc = float(roc_auc_score(clases, probabilidades))

            agregar_metrica(
                "modelo", "roc_auc", "__LOTE__", auc, len(evaluables), UMBRAL_AUC,
                detalle={
                    "estado": "evaluable" if auc is not None else "no_evaluable",
                    "media_cv": MEDIA_CV,
                    "de_cv": DE_CV,
                },
            )
            if auc is not None and auc < UMBRAL_AUC:
                agregar_alerta(
                    "bajo_desempeno", "roc_auc", "__LOTE__", auc, UMBRAL_AUC,
                    "Responsable del modelo", "Revisar desempeño y lotes consecutivos.",
                )

            registrar_filas(
                cursor, "MONITOREO",
                (*base, "TIPO_METRICA", "METRICA", "FEATURE"), metricas,
            )
            registrar_filas(
                cursor, "ALERTAS",
                (*base, "TIPO_ALERTA", "METRICA", "FEATURE"), alertas,
            )

        conexion.commit()

    return {
        "lote": solicitud.lote,
        "escenario": solicitud.escenario,
        "fecha_simulada": solicitud.fecha_simulada.isoformat(),
        "predicciones": len(filas),
        "etiquetas_disponibles": len(evaluables),
        "psi_vol_hist_20": resumen_volatilidad,
        "roc_auc": auc,
        "alertas_monitoreo": [
            {
                "tipo": fila["TIPO_ALERTA"],
                "metrica": fila["METRICA"],
                "feature": fila["FEATURE"],
                "valor": fila["VALOR"],
                "umbral": fila["UMBRAL"],
            }
            for fila in alertas
        ],
    }


@router.post("/interno/monitoreo")
def ejecutar_monitoreo(solicitud: SolicitudMonitoreo):
    try:
        return monitorear(solicitud)
    except HTTPException:
        raise
    except Exception:
        logger.exception("Falló el monitoreo del lote %s", solicitud.lote)
        raise HTTPException(
            status_code=503, detail="No se pudo completar el monitoreo."
        ) from None