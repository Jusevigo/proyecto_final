import json
from pathlib import Path

import mlflow
import mlflow.sklearn
import pandas as pd
from mlflow import MlflowClient
from sklearn.metrics import roc_auc_score


RAIZ = Path(__file__).resolve().parent
LOTES = RAIZ / "salidas" / "lotes"
FIXTURES = RAIZ / "tests" / "fixtures"

URI = "http://127.0.0.1:5000"
NOMBRE = "alerta-volatilidad-aapl-modelo"
RUN_ESPERADO = "a8e534f4bdb442e784182ef2aa660bf8"
TOLERANCIA = 1e-8


def main():
    mlflow.set_tracking_uri(URI)
    mlflow.set_registry_uri(URI)
    cliente = MlflowClient(tracking_uri=URI, registry_uri=URI)
    version = cliente.get_model_version_by_alias(NOMBRE, "champion")

    if version.run_id != RUN_ESPERADO:
        raise SystemExit(f"El alias apunta a otra corrida: {version.run_id}")

    corrida = cliente.get_run(version.run_id)
    if "roc_auc_test" not in corrida.data.metrics:
        raise SystemExit(
            f"No se encontró roc_auc_test. Métricas disponibles: "
            f"{sorted(corrida.data.metrics)}"
        )

    auc_registrado = corrida.data.metrics["roc_auc_test"]
    p80 = float(corrida.data.params["p80_final"])

    entradas = pd.read_csv(LOTES / "entradas.csv")
    etiquetas = pd.read_csv(LOTES / "etiquetas.csv")
    datos = entradas.merge(
        etiquetas,
        on=["lote", "fecha_sesion"],
        validate="one_to_one",
    )
    if len(entradas) != 805 or len(etiquetas) != 805 or len(datos) != 805:
        raise SystemExit("Se esperaban 805 sesiones alineadas en el hold-out.")

    modelo = mlflow.sklearn.load_model(f"models:/{NOMBRE}/{version.version}")
    columnas = list(modelo.feature_names_in_)
    X = datos.loc[:, columnas]
    y = datos["volatilidad_futura_5"].gt(p80).astype(int)
    indice_clase_alta = list(modelo.classes_).index(1)
    auc_recalculado = roc_auc_score(y, modelo.predict_proba(X)[:, indice_clase_alta])

    print(f"ROC-AUC registrado:  {auc_registrado:.12f}")
    print(f"ROC-AUC recalculado: {auc_recalculado:.12f}")
    if abs(auc_registrado - auc_recalculado) > TOLERANCIA:
        raise SystemExit("La métrica no coincide. Revisa el snapshot y las features.")

    ruta_modelo = FIXTURES / "champion"
    if ruta_modelo.exists():
        raise SystemExit(f"Ya existe {ruta_modelo}. Revisa la copia antes de sustituirla.")

    FIXTURES.mkdir(parents=True, exist_ok=True)
    mlflow.sklearn.save_model(modelo, str(ruta_modelo))
    X.assign(clase_alta=y).to_csv(FIXTURES / "muestra_holdout.csv", index=False)
    (FIXTURES / "metrica_champion.json").write_text(
        json.dumps(
            {
                "version": int(version.version),
                "run_id": version.run_id,
                "roc_auc_test": auc_registrado,
                "tolerancia_absoluta": TOLERANCIA,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"Modelo, muestra y métrica guardados en {FIXTURES}")


if __name__ == "__main__":
    main()