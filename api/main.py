import logging
import os
from contextlib import asynccontextmanager
from time import perf_counter
from uuid import uuid4

import mlflow
import mlflow.pyfunc
import pandas as pd
from fastapi import FastAPI, HTTPException, Response
from mlflow import MlflowClient

from api.auditoria import registrar_prediccion
from api.esquemas import SolicitudPrediccion


logger = logging.getLogger("uvicorn.error")

NOMBRE_MODELO = "alerta-volatilidad-aapl-modelo"
ALIAS = "champion"
UMBRAL_ALERTA = 0.9  # Provisional hasta cerrar el PSet 3.


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.modelo = None
    app.state.info_modelo = None

    uri = os.getenv("MLFLOW_TRACKING_URI", "http://127.0.0.1:5000")
    mlflow.set_tracking_uri(uri)
    mlflow.set_registry_uri(uri)

    try:
        cliente = MlflowClient(tracking_uri=uri, registry_uri=uri)
        version = cliente.get_model_version_by_alias(NOMBRE_MODELO, ALIAS)
        modelo_cargado = mlflow.pyfunc.load_model(
            f"models:/{NOMBRE_MODELO}/{version.version}"
        )
    except Exception:
        logger.exception("No se pudo cargar el modelo con alias %s", ALIAS)
    else:
        app.state.modelo = modelo_cargado
        app.state.info_modelo = {
            "nombre": NOMBRE_MODELO,
            "version": int(version.version),
            "alias": ALIAS,
            "run_id": version.run_id,
        }
        logger.info(
            "Modelo cargado: %s versión %s", NOMBRE_MODELO, version.version
        )

    yield


app = FastAPI(title="Alerta de volatilidad de AAPL", lifespan=lifespan)


@app.get("/salud")
def salud(response: Response):
    modelo_cargado = app.state.modelo is not None

    if not modelo_cargado:
        response.status_code = 503

    return {
        "estado": "listo" if modelo_cargado else "no_listo",
        "modelo_cargado": modelo_cargado,
    }


@app.get("/modelo")
def modelo():
    if app.state.info_modelo is None:
        raise HTTPException(
            status_code=503,
            detail="El modelo champion todavía no está cargado",
        )

    return app.state.info_modelo


@app.post("/predecir")
def predecir(solicitud: SolicitudPrediccion):
    inicio = perf_counter()
    modelo_cargado = app.state.modelo
    info_modelo = app.state.info_modelo
    id_prediccion = str(uuid4())

    if modelo_cargado is None or info_modelo is None:
        info_modelo = {
            "nombre": "buy_and_hold",
            "version": None,
            "run_id": None,
        }
        salida = {
            "id_prediccion": id_prediccion,
            "probabilidad": None,
            "alerta": False,
            "decision": "mantener_exposicion",
            "exposicion_recomendada": 1.0,
            "sesiones_de_reduccion": 0,
            "version_modelo": None,
            "respaldo": True,
        }
    else:
        caracteristicas = solicitud.caracteristicas.model_dump()
        entradas = pd.DataFrame([caracteristicas]).astype({"MES": "int32"})

        probabilidad = float(modelo_cargado.predict(entradas)[0, 1])
        alerta = probabilidad >= UMBRAL_ALERTA

        salida = {
            "id_prediccion": id_prediccion,
            "probabilidad": probabilidad,
            "alerta": alerta,
            "decision": "reducir_exposicion" if alerta else "no_emitir_alerta",
            "exposicion_recomendada": 0.75 if alerta else None,
            "sesiones_de_reduccion": 5 if alerta else 0,
            "version_modelo": info_modelo["version"],
        }

    latencia_ms = (perf_counter() - inicio) * 1000

    try:
        registrar_prediccion(solicitud, salida, info_modelo, latencia_ms)
    except Exception:
        logger.exception(
            "Falló el registro en Snowflake de la predicción %s",
            id_prediccion,
        )
        raise HTTPException(
            status_code=503,
            detail="No se pudo registrar la predicción en Snowflake",
        ) from None

    return salida