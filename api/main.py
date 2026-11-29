import json
import logging
import math
import os
from contextlib import asynccontextmanager
from datetime import date
from threading import Lock
from time import perf_counter
from typing import Annotated, Literal
from uuid import NAMESPACE_URL, uuid4, uuid5

import mlflow
import mlflow.pyfunc
import pandas as pd
from fastapi import FastAPI, HTTPException, Response
from mlflow import MlflowClient
from pydantic import BaseModel, ConfigDict, Field
from sklearn.metrics import roc_auc_score

from api.auditoria import abrir_conexion, registrar_prediccion
from api.esquemas import SolicitudPrediccion
from api.monitoreo import router as router_monitoreo
from api.reentrenamiento import router as router_reentrenamiento

from pathlib import Path

from fastapi import Request

logger = logging.getLogger("uvicorn.error")

NOMBRE_MODELO = "alerta-volatilidad-aapl-modelo"
ALIAS = "champion"
UMBRAL_ALERTA = 0.9
P80_SIMULACION = 2.1071866691592733
BLOQUEO_LOTES = Lock()


class SolicitudLote(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lote: Annotated[int, Field(ge=1, le=8)]
    fecha_simulada: date
    escenario: Literal["original_v1", "deriva_vol_hist_20_x2"] = "original_v1"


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
        logger.info("Modelo cargado: %s versión %s", NOMBRE_MODELO, version.version)

    yield


app = FastAPI(title="Alerta de volatilidad de AAPL", lifespan=lifespan)
app.include_router(router_monitoreo)
app.include_router(router_reentrenamiento)

@app.middleware("http")
async def registrar_solicitud_batch(request: Request, call_next):
    if request.method != "POST" or request.url.path != "/interno/lotes":
        return await call_next(request)

    inicio = perf_counter()
    estado = 500
    try:
        respuesta = await call_next(request)
        estado = respuesta.status_code
        return respuesta
    finally:
        evento = {
            "lote": request.headers.get("X-PSet4-Lote"),
            "escenario": request.headers.get("X-PSet4-Escenario"),
            "fecha_simulada": request.headers.get("X-PSet4-Corte"),
            "estado_http": estado,
            "latencia_http_ms": (perf_counter() - inicio) * 1000,
        }
        ruta = Path(
            os.getenv(
                "RUTA_TELEMETRIA_BATCH",
                "/app/telemetria/solicitudes_batch.jsonl",
            )
        )
        try:
            ruta.parent.mkdir(parents=True, exist_ok=True)
            with ruta.open("a", encoding="utf-8") as archivo:
                archivo.write(json.dumps(evento) + "\n")
        except OSError:
            logging.getLogger("uvicorn.error").exception(
                "No se pudo guardar la telemetria de la solicitud batch."
            )

def puntuar(modelo_cargado, solicitudes):
    entradas = pd.DataFrame(
        [solicitud.caracteristicas.model_dump() for solicitud in solicitudes]
    ).astype({"MES": "int32"})
    return modelo_cargado.predict(entradas)[:, 1]


def construir_salida(id_prediccion, probabilidad, version):
    alerta = probabilidad >= UMBRAL_ALERTA
    return {
        "id_prediccion": id_prediccion,
        "probabilidad": probabilidad,
        "alerta": alerta,
        "decision": "reducir_exposicion" if alerta else "no_emitir_alerta",
        "exposicion_recomendada": 0.75 if alerta else None,
        "sesiones_de_reduccion": 5 if alerta else 0,
        "version_modelo": version,
    }


def coincide_entrada_auditada(entrada_guardada: dict, entrada_esperada: dict) -> bool:
    metadata_guardada = {
        clave: valor for clave, valor in entrada_guardada.items()
        if clave != "caracteristicas"
    }
    metadata_esperada = {
        clave: valor for clave, valor in entrada_esperada.items()
        if clave != "caracteristicas"
    }
    if metadata_guardada != metadata_esperada:
        return False

    campos_guardados = entrada_guardada.get("caracteristicas")
    campos_esperados = entrada_esperada["caracteristicas"]
    if not isinstance(campos_guardados, dict):
        return False
    if campos_guardados.keys() != campos_esperados.keys():
        return False

    for campo, esperado in campos_esperados.items():
        guardado = campos_guardados[campo]
        if campo == "MES":
            if type(guardado) is not int or guardado != esperado:
                return False
        elif type(guardado) not in (int, float) or not math.isclose(
            guardado, esperado, rel_tol=1e-15, abs_tol=0.0
        ):
            return False

    return True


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


def respaldo_forzado() -> bool:
    return os.getenv("FORZAR_RESPALDO", "0").strip() == "1"


@app.post("/predecir")
def predecir(solicitud: SolicitudPrediccion):
    inicio = perf_counter()
    modelo_cargado = app.state.modelo
    info_modelo = app.state.info_modelo
    id_prediccion = str(uuid4())

    if respaldo_forzado() or modelo_cargado is None or info_modelo is None:
        info_modelo = {"nombre": "buy_and_hold", "version": None, "run_id": None}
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
        probabilidad = float(puntuar(modelo_cargado, [solicitud])[0])
        salida = construir_salida(id_prediccion, probabilidad, info_modelo["version"])

    latencia_ms = (perf_counter() - inicio) * 1000
    try:
        registrar_prediccion(solicitud, salida, info_modelo, latencia_ms)
    except Exception:
        logger.exception("Falló el registro de la predicción %s", id_prediccion)
        raise HTTPException(
            status_code=503,
            detail="No se pudo registrar la predicción en Snowflake",
        ) from None

    return salida


@app.post("/interno/lotes")
def procesar_lote(lote: SolicitudLote):
    if respaldo_forzado():
        raise HTTPException(
            status_code=503,
            detail="Respaldo forzado activo. La inferencia por lotes está suspendida.",
        )
    modelo_cargado = app.state.modelo
    info = app.state.info_modelo
    if modelo_cargado is None or info is None:
        raise HTTPException(status_code=503, detail="Champion no disponible")

    # El Dockerfile ejecuta un solo proceso Uvicorn. Serializamos los lotes
    # para que dos solicitudes al mismo proceso no escriban la misma sesión.
    with BLOQUEO_LOTES:
        try:
            return ejecutar_lote(lote, modelo_cargado, info)
        except HTTPException:
            raise
        except Exception:
            logger.exception("Falló el lote %s, escenario %s", lote.lote, lote.escenario)
            raise HTTPException(
                status_code=503, detail="No se pudo completar el lote"
            ) from None


def ejecutar_lote(lote, modelo_cargado, info):
    simulacion = {"escenario": lote.escenario, "lote": lote.lote}
    entradas = {}
    salidas = {}

    with abrir_conexion() as conexion:
        conexion.autocommit(False)
        with conexion.cursor() as cursor:
            cursor.execute(
                """
                SELECT FECHA_SESION, SIMBOLO, CARACTERISTICAS_JSON
                FROM PSET2_DB.OBT.LOTES_ENTRADAS
                WHERE LOTE = %s AND FECHA_SESION <= %s
                ORDER BY FECHA_SESION, SIMBOLO
                """,
                (lote.lote, lote.fecha_simulada),
            )
            for fecha, simbolo, caracteristicas_json in cursor.fetchall():
                caracteristicas = json.loads(caracteristicas_json)
                if lote.escenario == "deriva_vol_hist_20_x2":
                    caracteristicas["VOL_HIST_20"] *= 2

                solicitud = SolicitudPrediccion(
                    simbolo=simbolo,
                    fecha_sesion=fecha,
                    caracteristicas=caracteristicas,
                )
                clave = (fecha, simbolo)
                if clave in entradas:
                    raise RuntimeError(f"Entrada duplicada: {clave}")

                identidad = [
                    lote.escenario,
                    lote.lote,
                    simbolo,
                    fecha.isoformat(),
                    info["nombre"],
                    info["version"],
                    info["run_id"],
                ]
                id_prediccion = str(uuid5(NAMESPACE_URL, json.dumps(identidad)))
                entrada = solicitud.model_dump(mode="json")
                entrada["_simulacion"] = simulacion
                entradas[clave] = (solicitud, id_prediccion, entrada)

            if not entradas:
                raise HTTPException(status_code=422, detail="El corte no contiene sesiones")

            cursor.execute(
                """
                SELECT FECHA_SESION, SIMBOLO, ID_PREDICCION,
                       TO_JSON(ENTRADA), TO_JSON(SALIDA)
                FROM PSET2_DB.OBT.PREDICCIONES
                WHERE ENTRADA:"_simulacion":"escenario"::STRING = %s
                  AND ENTRADA:"_simulacion":"lote"::NUMBER = %s
                  AND FECHA_SESION <= %s
                  AND NOMBRE_MODELO = %s AND VERSION_MODELO = %s AND RUN_ID = %s
                """,
                (
                    lote.escenario,
                    lote.lote,
                    lote.fecha_simulada,
                    info["nombre"],
                    info["version"],
                    info["run_id"],
                ),
            )
            for fecha, simbolo, id_guardado, entrada_json, salida_json in cursor.fetchall():
                clave = (fecha, simbolo)
                if clave not in entradas or clave in salidas:
                    raise RuntimeError(f"Auditoría inconsistente para {clave}")

                _, id_esperado, entrada = entradas[clave]
                if id_guardado != id_esperado:
                    raise HTTPException(
                        status_code=409,
                        detail=f"El ID auditado no coincide para {simbolo} {fecha}",
                    )
                if not coincide_entrada_auditada(json.loads(entrada_json), entrada):
                    raise HTTPException(
                        status_code=409,
                        detail=f"La entrada auditada cambió para {simbolo} {fecha}",
                    )

                salidas[clave] = json.loads(salida_json)

            recuperadas = len(salidas)
            pendientes = [clave for clave in entradas if clave not in salidas]
            if pendientes:
                inicio = perf_counter()
                probabilidades = puntuar(
                    modelo_cargado, [entradas[clave][0] for clave in pendientes]
                )
                latencia_media_ms = (perf_counter() - inicio) * 1000 / len(pendientes)

                filas = []
                for clave, probabilidad in zip(pendientes, probabilidades, strict=True):
                    solicitud, id_prediccion, entrada = entradas[clave]
                    salida = construir_salida(
                        id_prediccion, float(probabilidad), info["version"]
                    )
                    filas.append({
                        "id_prediccion": id_prediccion,
                        "fecha_sesion": solicitud.fecha_sesion.isoformat(),
                        "simbolo": solicitud.simbolo,
                        "entrada": entrada,
                        "salida": salida,
                    })
                    salidas[clave] = salida

                cursor.execute(
                    """
                    INSERT INTO PSET2_DB.OBT.PREDICCIONES (
                        ID_PREDICCION, FECHA_SESION, TIMESTAMP_PREDICCION,
                        SIMBOLO, ENTRADA, SALIDA, NOMBRE_MODELO,
                        VERSION_MODELO, RUN_ID, LATENCIA_MS
                    )
                    SELECT
                        f.VALUE:id_prediccion::STRING,
                        TO_DATE(f.VALUE:fecha_sesion::STRING),
                        CURRENT_TIMESTAMP()::TIMESTAMP_TZ,
                        f.VALUE:simbolo::STRING,
                        f.VALUE:entrada,
                        f.VALUE:salida,
                        %s, %s, %s, %s
                    FROM TABLE(FLATTEN(INPUT => PARSE_JSON(%s))) f
                    """,
                    (
                        info["nombre"],
                        info["version"],
                        info["run_id"],
                        latencia_media_ms,
                        json.dumps(filas, allow_nan=False),
                    ),
                )

            cursor.execute(
                """
                SELECT FECHA_SESION, VOLATILIDAD_FUTURA_5
                FROM PSET2_DB.OBT.LOTES_ETIQUETAS
                WHERE LOTE = %s AND FECHA_SESION <= %s
                  AND FECHA_DISPONIBILIDAD <= %s
                  AND VOLATILIDAD_FUTURA_5 IS NOT NULL
                """,
                (lote.lote, lote.fecha_simulada, lote.fecha_simulada),
            )
            etiquetas = cursor.fetchall()
            if len({fecha for fecha, _ in etiquetas}) != len(etiquetas):
                raise RuntimeError("Hay etiquetas duplicadas para el lote")

            evaluables = [
                (
                    float(volatilidad) > P80_SIMULACION,
                    salidas[(fecha, "AAPL")]["probabilidad"],
                )
                for fecha, volatilidad in etiquetas
                if (fecha, "AAPL") in salidas
            ]
            auc = None
            if len({clase for clase, _ in evaluables}) == 2:
                clases, probabilidades = zip(*evaluables)
                auc = float(roc_auc_score(clases, probabilidades))

        conexion.commit()

    return {
        "lote": lote.lote,
        "escenario": lote.escenario,
        "fecha_simulada": lote.fecha_simulada.isoformat(),
        "version_modelo": info["version"],
        "run_id": info["run_id"],
        "predicciones": len(salidas),
        "recuperadas": recuperadas,
        "nuevas": len(pendientes),
        "alertas": sum(salida["alerta"] for salida in salidas.values()),
        "etiquetas_disponibles": len(evaluables),
        "etiquetas_pendientes": len(salidas) - len(evaluables),
        "roc_auc": auc,
    }