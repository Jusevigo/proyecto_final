import logging
import os
from threading import Lock
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException
from mlflow import MlflowClient
from pydantic import BaseModel, ConfigDict, Field

from api.auditoria import abrir_conexion
from preparar_reentrenamiento import main as preparar_entrenamiento
from registrar_challenger_lote8 import (
    CLAVE_REENTRENAMIENTO,
    NOMBRE_MODELO,
    RUN_ID_CHAMPION,
    main as registrar_challenger,
)


router = APIRouter()
logger = logging.getLogger("uvicorn.error")
bloqueo = Lock()

CIERRES = {7: "2026-04-30", 8: "2026-09-23"}

SQL_DISPARADOR = """
    SELECT LOTE, VALOR, UMBRAL
    FROM PSET2_DB.OBT.MONITOREO
    WHERE SIMBOLO = 'AAPL'
      AND VERSION_MODELO = 1
      AND RUN_ID = %s
      AND TIPO_METRICA = 'modelo'
      AND METRICA = 'roc_auc'
      AND FEATURE = '__LOTE__'
      AND (
          (LOTE = 7 AND ESCENARIO = 'original_v1' AND FECHA_SIMULADA = TO_DATE(%s))
          OR (LOTE = 8 AND ESCENARIO = %s AND FECHA_SIMULADA = TO_DATE(%s))
      )
    ORDER BY LOTE
"""


class SolicitudReentrenamiento(BaseModel):
    model_config = ConfigDict(extra="forbid")

    execution_id: Annotated[str, Field(min_length=1, max_length=100)]
    solo_verificar: bool = True
    escenario: Literal["original_v1", "deriva_vol_hist_20_x2"] = "original_v1"


def verificar_disparador(escenario: str):
    with abrir_conexion() as conexion, conexion.cursor() as cursor:
        cursor.execute(
            SQL_DISPARADOR,
            (RUN_ID_CHAMPION, CIERRES[7], escenario, CIERRES[8]),
        )
        filas = cursor.fetchall()

    if [lote for lote, _, _ in filas] != [7, 8]:
        raise HTTPException(
            status_code=409,
            detail="Se requiere una fila de monitoreo para cada cierre de los lotes 7 y 8.",
        )

    if not all(
        auc is not None and umbral is not None and auc < umbral
        for _, auc, umbral in filas
    ):
        raise HTTPException(
            status_code=409,
            detail="Los lotes 7 y 8 no cumplen la regla de bajo desempeno consecutivo.",
        )

    return [
        {"lote": lote, "roc_auc": float(auc), "umbral": float(umbral)}
        for lote, auc, umbral in filas
    ]


def buscar_resultado_previo(escenario: str):
    uri = os.getenv("MLFLOW_TRACKING_URI", "http://127.0.0.1:5000")
    cliente = MlflowClient(tracking_uri=uri, registry_uri=uri)
    experimento = cliente.get_run(RUN_ID_CHAMPION).info.experiment_id
    clave = CLAVE_REENTRENAMIENTO.replace(":original_v1:", f":{escenario}:")
    corridas = cliente.search_runs(
        experiment_ids=[experimento],
        filter_string=f"tags.clave_reentrenamiento = '{clave}'",
        max_results=2,
    )

    if not corridas:
        return None

    if len(corridas) != 1:
        raise HTTPException(
            status_code=409,
            detail="Hay varias corridas para el mismo cierre. Revisa MLflow.",
        )

    corrida = corridas[0]
    run_id = corrida.info.run_id
    decision = corrida.data.tags.get("decision_promocion")
    decisiones_cerradas = {
        "rechazada_en_revision_humana",
        "aprobada_en_revision_humana",
        "promocion_bloqueada",
    }

    if corrida.info.status != "FINISHED" or decision not in decisiones_cerradas:
        raise HTTPException(
            status_code=409,
            detail=f"El cierre ya tiene una corrida sin decision confirmada: {run_id}.",
        )

    versiones = [
        version
        for version in cliente.search_model_versions(f"name = '{NOMBRE_MODELO}'")
        if version.run_id == run_id
    ]
    if len(versiones) != 1 or versiones[0].status != "READY":
        raise HTTPException(
            status_code=409,
            detail=f"No se encontro una unica version lista para la corrida {run_id}.",
        )

    return {
        "run_id": run_id,
        "version": str(versiones[0].version),
        "decision": decision,
    }


@router.post("/interno/reentrenamiento/lote8")
def reentrenar_lote8(solicitud: SolicitudReentrenamiento):
    if not bloqueo.acquire(blocking=False):
        raise HTTPException(
            status_code=409,
            detail="Ya hay un reentrenamiento en curso en esta API.",
        )

    try:
        respuesta = {
            "escenario": solicitud.escenario,
            "disparador": verificar_disparador(solicitud.escenario),
            "execution_id": solicitud.execution_id,
        }

        if solicitud.solo_verificar:
            return {"modo": "verificacion", **respuesta}

        anterior = buscar_resultado_previo(solicitud.escenario)
        if anterior is not None:
            return {"modo": "reutilizado", **respuesta, **anterior}

        preparar_entrenamiento()
        resultado = registrar_challenger(
            execution_id=solicitud.execution_id,
            escenario=solicitud.escenario,
        )
        return {"modo": "nuevo", **respuesta, **resultado}

    except HTTPException:
        raise
    except Exception:
        logger.exception(
            "Fallo el reentrenamiento del lote 8 en la ejecucion %s",
            solicitud.execution_id,
        )
        raise HTTPException(
            status_code=503,
            detail="Fallo el reentrenamiento. Revisa MLflow y los logs antes de repetir.",
        ) from None
    finally:
        bloqueo.release()