import csv
import json
from pathlib import Path

from api.auditoria import abrir_conexion


LOTES = Path(__file__).resolve().parent / "salidas" / "lotes"
ESQUEMA = "PSET2_DB.OBT"


def leer_csv(nombre):
    with (LOTES / nombre).open(encoding="utf-8-sig", newline="") as archivo:
        return list(csv.DictReader(archivo))


def clave(fila):
    return int(fila["lote"]), fila["fecha_sesion"]


def cargar_tabla(cursor, nombre, columnas, filas):
    destino = f"{ESQUEMA}.{nombre}"
    temporal = f"{ESQUEMA}.TMP_{nombre}"
    campos = ", ".join(columnas)
    definicion = ", ".join(
        f"{campo} {tipo} NOT NULL" for campo, tipo in columnas.items()
    )
    parametros = ", ".join(["%s"] * len(columnas))

    cursor.execute(f"CREATE TABLE IF NOT EXISTS {destino} ({definicion})")
    cursor.execute(f"CREATE TEMPORARY TABLE {temporal} ({definicion})")
    cursor.executemany(
        f"INSERT INTO {temporal} ({campos}) VALUES ({parametros})", filas
    )
    cursor.execute(f"""
        MERGE INTO {destino} AS destino
        USING {temporal} AS origen
        ON destino.LOTE = origen.LOTE
           AND destino.FECHA_SESION = origen.FECHA_SESION
        WHEN MATCHED THEN UPDATE ALL BY NAME
        WHEN NOT MATCHED THEN INSERT ALL BY NAME
    """)
    cursor.execute(f"""
        SELECT LOTE, COUNT(*)
        FROM {destino}
        GROUP BY LOTE
        ORDER BY LOTE
    """)
    print(f"{nombre}: {cursor.fetchall()}")


def main():
    entradas = leer_csv("entradas.csv")
    etiquetas = leer_csv("etiquetas.csv")
    claves_entradas = {clave(fila) for fila in entradas}
    claves_etiquetas = {clave(fila) for fila in etiquetas}

    if (
        len(entradas) != 805
        or len(etiquetas) != 805
        or len(claves_entradas) != 805
        or claves_entradas != claves_etiquetas
    ):
        raise SystemExit("Se esperaban 805 sesiones únicas y alineadas.")

    filas_entradas = []
    for fila in entradas:
        caracteristicas = {
            campo: int(valor) if campo == "MES" else float(valor)
            for campo, valor in fila.items()
            if campo not in {"lote", "fecha_sesion", "simbolo"}
        }
        filas_entradas.append(
            (*clave(fila), fila["simbolo"], json.dumps(caracteristicas, allow_nan=False))
        )

    filas_etiquetas = [
        (
            *clave(fila),
            float(fila["volatilidad_futura_5"]),
            fila["fecha_disponibilidad"],
        )
        for fila in etiquetas
    ]

    with abrir_conexion() as conexion:
        with conexion.cursor() as cursor:
            cargar_tabla(
                cursor,
                "LOTES_ENTRADAS",
                {
                    "LOTE": "INTEGER",
                    "FECHA_SESION": "DATE",
                    "SIMBOLO": "VARCHAR",
                    "CARACTERISTICAS_JSON": "VARCHAR",
                },
                filas_entradas,
            )
            cargar_tabla(
                cursor,
                "LOTES_ETIQUETAS",
                {
                    "LOTE": "INTEGER",
                    "FECHA_SESION": "DATE",
                    "VOLATILIDAD_FUTURA_5": "FLOAT",
                    "FECHA_DISPONIBILIDAD": "DATE",
                },
                filas_etiquetas,
            )


if __name__ == "__main__":
    main()