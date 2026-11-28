import argparse
from pathlib import Path

import httpx
import pandas as pd

from api.esquemas import CaracteristicasPrediccion


DIRECTORIO = Path(__file__).resolve().parent / "salidas" / "lotes"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--lote", type=int, choices=range(1, 9), required=True)
    parser.add_argument("--limite", type=int, choices=[1])
    parser.add_argument("--api-url", default="http://127.0.0.1:8000")
    args = parser.parse_args()

    entradas = pd.read_csv(DIRECTORIO / "entradas.csv")
    filas = entradas.loc[entradas["lote"].eq(args.lote)].sort_values("fecha_sesion")
    if filas.empty:
        raise SystemExit(f"No hay sesiones para el lote {args.lote}.")

    destino = DIRECTORIO / f"predicciones_lote_{args.lote:02d}.csv"
    columnas = list(CaracteristicasPrediccion.model_fields)

    with httpx.Client(base_url=args.api_url, timeout=60) as cliente:
        respuesta_modelo = cliente.get("/modelo")
        if respuesta_modelo.status_code != 200:
            raise SystemExit(
                f"/modelo respondió {respuesta_modelo.status_code}: "
                f"{respuesta_modelo.text}"
            )

        modelo = respuesta_modelo.json()

        if destino.exists():
            previas = pd.read_csv(destino, dtype={"run_id": str})
            if not (
                previas["run_id"].eq(modelo["run_id"]).all()
                and previas["version_modelo"].eq(modelo["version"]).all()
            ):
                raise SystemExit(
                    f"{destino.name} corresponde a otra versión o corrida. "
                    "Archívalo antes de volver a puntuar este lote."
                )
            filas = filas.loc[~filas["fecha_sesion"].isin(previas["fecha_sesion"])]

        if args.limite:
            filas = filas.head(args.limite)

        for fila in filas.to_dict("records"):
            solicitud = {
                "simbolo": fila["simbolo"],
                "fecha_sesion": fila["fecha_sesion"],
                "caracteristicas": {columna: fila[columna] for columna in columnas},
            }

            try:
                respuesta = cliente.post("/predecir", json=solicitud)
            except httpx.RequestError as error:
                raise SystemExit(
                    f"{fila['fecha_sesion']}: {error}. "
                    "Revisa Snowflake antes de reenviar esta sesión."
                ) from error

            if respuesta.status_code != 200:
                raise SystemExit(
                    f"{fila['fecha_sesion']}: HTTP {respuesta.status_code} "
                    f"{respuesta.text}"
                )

            resultado = respuesta.json()
            if resultado["version_modelo"] != modelo["version"]:
                raise SystemExit(
                    f"El modelo cambió durante el lote. "
                    f"Revisa el ID {resultado['id_prediccion']} en Snowflake."
                )

            registro = {
                "lote": args.lote,
                "fecha_sesion": fila["fecha_sesion"],
                "simbolo": fila["simbolo"],
                "run_id": modelo["run_id"],
                **resultado,
            }
            pd.DataFrame([registro]).to_csv(
                destino, mode="a", header=not destino.exists(), index=False
            )
            print(f"{fila['fecha_sesion']} → {resultado['id_prediccion']}", flush=True)

    print(f"Predicciones nuevas guardadas: {len(filas)}")


if __name__ == "__main__":
    main()