import csv
import json
from datetime import date
from pathlib import Path

from api.auditoria import abrir_conexion
from api.esquemas import CaracteristicasPrediccion


RUN_ID = "a8e534f4bdb442e784182ef2aa660bf8"
SIMBOLO = "AAPL"
REFERENCIA = Path("salidas/monitoreo/referencia_entrenamiento.csv")

SQL_CARGA = """
    MERGE INTO PSET2_DB.OBT.REFERENCIA_MONITOREO destino
    USING (
        SELECT
            %s AS RUN_ID,
            %s AS SIMBOLO,
            TO_DATE(f.VALUE:fecha_sesion::STRING) AS FECHA_SESION,
            f.VALUE:caracteristicas AS CARACTERISTICAS
        FROM TABLE(FLATTEN(INPUT => PARSE_JSON(%s))) f
    ) origen
       ON destino.RUN_ID = origen.RUN_ID
      AND destino.SIMBOLO = origen.SIMBOLO
      AND destino.FECHA_SESION = origen.FECHA_SESION
    WHEN NOT MATCHED THEN INSERT (
        RUN_ID, SIMBOLO, FECHA_SESION, CARACTERISTICAS
    ) VALUES (
        origen.RUN_ID, origen.SIMBOLO, origen.FECHA_SESION,
        origen.CARACTERISTICAS
    )
"""


def main():
    columnas = list(CaracteristicasPrediccion.model_fields)
    filas = []

    with REFERENCIA.open(encoding="utf-8-sig", newline="") as archivo:
        for fila in csv.DictReader(archivo):
            fecha = date.fromisoformat(fila["fecha_sesion"])
            valores = {
                columna: int(fila[columna]) if columna == "MES" else float(fila[columna])
                for columna in columnas
            }
            caracteristicas = CaracteristicasPrediccion.model_validate(valores)
            filas.append({
                "fecha_sesion": fecha.isoformat(),
                "caracteristicas": caracteristicas.model_dump(mode="json"),
            })

    fechas = {fila["fecha_sesion"] for fila in filas}
    if len(filas) != 3212 or len(fechas) != 3212:
        raise ValueError("Se esperaban 3212 sesiones únicas en la referencia.")
    if min(fechas) != "2010-09-27" or max(fechas) != "2023-06-30":
        raise ValueError("Las fechas no coinciden con la referencia verificada.")

    with abrir_conexion() as conexion, conexion.cursor() as cursor:
        cursor.execute(
            SQL_CARGA, (RUN_ID, SIMBOLO, json.dumps(filas, allow_nan=False))
        )
        cursor.execute(
            """
            SELECT COUNT(*), COUNT(DISTINCT FECHA_SESION),
                   MIN(FECHA_SESION), MAX(FECHA_SESION)
            FROM PSET2_DB.OBT.REFERENCIA_MONITOREO
            WHERE RUN_ID = %s AND SIMBOLO = %s
            """,
            (RUN_ID, SIMBOLO),
        )
        total, distintas, inicio, fin = cursor.fetchone()

    print(f"Filas en Snowflake: {total}")
    print(f"Sesiones distintas: {distintas}")
    print(f"Primera sesión: {inicio}")
    print(f"Última sesión: {fin}")

    if (total, distintas, str(inicio), str(fin)) != (
        3212, 3212, "2010-09-27", "2023-06-30"
    ):
        raise RuntimeError("La referencia guardada no pasó el conteo de verificación.")


if __name__ == "__main__":
    main()