import json
import os
from pathlib import Path
from time import sleep

import snowflake.connector
from dotenv import load_dotenv
from snowflake.connector.errors import OperationalError

from api.esquemas import SolicitudPrediccion


RAIZ_PROYECTO = Path(__file__).resolve().parents[1]


def abrir_conexion():
    load_dotenv(RAIZ_PROYECTO / ".env", override=False)

    parametros = {
        "account": os.environ["SNOWFLAKE_ACCOUNT"],
        "user": os.environ["SNOWFLAKE_USER"],
        "password": os.environ["SNOWFLAKE_PASSWORD"],
        "role": "PSET2_ROLE",
        "warehouse": "COMPUTE_WH",
        "database": "PSET2_DB",
        "schema": "OBT",
        "login_timeout": 45,
        "autocommit": True,
    }

    try:
        return snowflake.connector.connect(**parametros)
    except OperationalError as error:
        if error.sqlstate != "HYT00":
            raise
        sleep(5)

    return snowflake.connector.connect(**parametros)


def registrar_prediccion(
    solicitud: SolicitudPrediccion,
    salida: dict,
    info_modelo: dict,
    latencia_ms: float,
):
    sql = """
        INSERT INTO PSET2_DB.OBT.PREDICCIONES (
            ID_PREDICCION, FECHA_SESION, TIMESTAMP_PREDICCION, SIMBOLO,
            ENTRADA, SALIDA, NOMBRE_MODELO, VERSION_MODELO, RUN_ID, LATENCIA_MS
        )
        SELECT %s, TO_DATE(%s), CURRENT_TIMESTAMP()::TIMESTAMP_TZ, %s,
               PARSE_JSON(%s), PARSE_JSON(%s), %s, %s, %s, %s
    """
    parametros = (
        salida["id_prediccion"],
        solicitud.fecha_sesion.isoformat(),
        solicitud.simbolo,
        solicitud.model_dump_json(),
        json.dumps(salida, allow_nan=False),
        info_modelo["nombre"],
        info_modelo["version"],
        info_modelo["run_id"],
        latencia_ms,
    )

    with abrir_conexion() as conexion:
        with conexion.cursor() as cursor:
            cursor.execute(sql, parametros)