import argparse
from pathlib import Path

import pandas as pd
from sklearn.metrics import precision_score, recall_score, roc_auc_score


DIRECTORIO = Path(__file__).resolve().parent / "salidas" / "lotes"
CLAVES = ["lote", "fecha_sesion"]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--p80", type=float, required=True)
    parser.add_argument("--fecha-simulada", required=True, help="AAAA-MM-DD")
    args = parser.parse_args()
    fecha_simulada = pd.Timestamp(args.fecha_simulada)

    archivos = sorted(DIRECTORIO.glob("predicciones_lote_*.csv"))
    if not archivos:
        raise SystemExit("Aún no hay predicciones. Ejecuta primero ejecutar_lote.py.")

    predicciones = pd.concat(
        [pd.read_csv(archivo, parse_dates=["fecha_sesion"]) for archivo in archivos],
        ignore_index=True,
    )
    etiquetas = pd.read_csv(
        DIRECTORIO / "etiquetas.csv",
        parse_dates=["fecha_sesion", "fecha_disponibilidad"],
    )

    predicciones = predicciones.loc[
        predicciones["fecha_sesion"].le(fecha_simulada)
    ]
    datos = predicciones.merge(
        etiquetas, on=CLAVES, how="left", validate="one_to_one", indicator=True
    )
    if datos["_merge"].ne("both").any():
        raise SystemExit("Hay predicciones sin fecha correspondiente en etiquetas.csv.")

    resultados = []
    for lote, filas in datos.groupby("lote", sort=True):
        evaluables = filas.loc[filas["fecha_disponibilidad"].le(fecha_simulada)]
        resultado = {
            "fecha_simulada": fecha_simulada.date().isoformat(),
            "lote": lote,
            "predicciones": len(filas),
            "alertas": int(filas["alerta"].sum()),
            "etiquetas_disponibles": len(evaluables),
            "etiquetas_pendientes": len(filas) - len(evaluables),
            "roc_auc": None,
            "precision_alerta": None,
            "recall_alerta": None,
        }

        if not evaluables.empty:
            real = evaluables["volatilidad_futura_5"].gt(args.p80)
            alertas = evaluables["alerta"]

            if real.nunique() == 2:
                resultado["roc_auc"] = roc_auc_score(
                    real, evaluables["probabilidad"]
                )
            if alertas.any():
                resultado["precision_alerta"] = precision_score(real, alertas)
            if real.any():
                resultado["recall_alerta"] = recall_score(real, alertas)

        resultados.append(resultado)

    if not resultados:
        raise SystemExit("No hay predicciones hasta la fecha simulada indicada.")

    resumen = pd.DataFrame(resultados)
    destino = DIRECTORIO / f"metricas_lotes_{fecha_simulada.date().isoformat()}.csv"
    resumen.to_csv(destino, index=False)
    print(resumen.to_string(index=False))
    print(f"\nResultados guardados en: {destino}")


if __name__ == "__main__":
    main()