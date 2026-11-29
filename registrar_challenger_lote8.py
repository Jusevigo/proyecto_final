import hashlib
import os

os.environ.setdefault("MLFLOW_HTTP_REQUEST_MAX_RETRIES", "0")
os.environ.setdefault("MLFLOW_HTTP_REQUEST_TIMEOUT", "30")

import mlflow
import mlflow.sklearn
import pandas as pd
from mlflow import MlflowClient
from mlflow.models import infer_signature

from comparar_negocio_lote8 import main as evaluar_negocio_reservado
from evaluar_challenger_lote8 import (
    ARCHIVO_ENTRENAMIENTO,
    CORTE,
    FEATURES,
    INICIO_LOTE_8,
    P80,
    RUN_ID_CHAMPION,
    UMBRAL_ALERTA,
    ajustar_challenger,
    comparar,
    leer_evaluacion,
)
from evaluar_promocion_pliegues import main as evaluar_pliegues
from regla_promocion import evaluar_elegibilidad


NOMBRE_MODELO = "alerta-volatilidad-aapl-modelo"
CLAVE_REENTRENAMIENTO = (
    f"{NOMBRE_MODELO}:{RUN_ID_CHAMPION}:original_v1:lote8:{CORTE}"
)
URI_MLFLOW = os.getenv("MLFLOW_TRACKING_URI", "http://127.0.0.1:5000")


def main(
    execution_id: str | None = None,
    escenario: str = "original_v1",
) -> dict:
    mlflow.set_tracking_uri(URI_MLFLOW)
    mlflow.set_registry_uri(URI_MLFLOW)
    cliente = MlflowClient(tracking_uri=URI_MLFLOW, registry_uri=URI_MLFLOW)

    champion = cliente.get_model_version_by_alias(NOMBRE_MODELO, "champion")
    if str(champion.version) != "1" or champion.run_id != RUN_ID_CHAMPION:
        raise RuntimeError("El champion activo no coincide con el modelo evaluado.")

    experiment_id = cliente.get_run(RUN_ID_CHAMPION).info.experiment_id
    evaluacion = leer_evaluacion()
    pipeline = ajustar_challenger()
    resultados = comparar(pipeline, evaluacion)
    comparacion = resultados.to_dict(orient="records")

    negocio_reservado = evaluar_negocio_reservado(
        pipeline=pipeline,
        evaluacion=evaluacion,
    )
    pliegues = evaluar_pliegues()
    elegibilidad = evaluar_elegibilidad(pliegues, negocio_reservado)

    ejemplo = pd.read_csv(
        ARCHIVO_ENTRENAMIENTO, usecols=FEATURES, nrows=5
    )[FEATURES].astype({"MES": "int32"})
    firma = infer_signature(ejemplo, pipeline.predict_proba(ejemplo))

    tags = {
        "fase": "reentrenamiento",
        "motivo": f"ROC-AUC bajo en lote 7 original y lote 8 ({escenario})",
        "run_id_champion": RUN_ID_CHAMPION,
        "decision_promocion": "pendiente_revision_humana",
    }
    if execution_id is not None:
        tags["kestra_execution_id"] = execution_id
        tags["clave_reentrenamiento"] = CLAVE_REENTRENAMIENTO.replace(
            ":original_v1:", f":{escenario}:"
        )

    with mlflow.start_run(
        experiment_id=experiment_id,
        run_name="reentrenamiento_lote8_random_forest",
        tags=tags,
    ) as corrida:
        mlflow.log_params({
            "lote_evaluacion": 8,
            "inicio_lote_reservado": str(INICIO_LOTE_8.date()),
            "corte_evaluacion": CORTE,
            "p80_champion": P80,
            "umbral_alerta": UMBRAL_ALERTA,
            "filas_entrenamiento": 3917,
            "sha256_csv_entrenamiento": hashlib.sha256(
                ARCHIVO_ENTRENAMIENTO.read_bytes()
            ).hexdigest(),
            **{
                f"modelo__{clave}": valor
                for clave, valor in pipeline.named_steps["modelo"].get_params().items()
            },
        })

        for fila in comparacion:
            escenario_evaluado = fila["escenario"]
            mlflow.log_metrics({
                f"{metrica}_{escenario_evaluado}": float(valor)
                for metrica, valor in fila.items()
                if metrica != "escenario"
            })

        mlflow.log_dict(elegibilidad, "evaluacion/elegibilidad_promocion.json")

        run_id = corrida.info.run_id
        print(f"Publicando modelo del run {run_id}...", flush=True)

        modelo = mlflow.sklearn.log_model(
            sk_model=pipeline,
            name="modelo",
            registered_model_name=NOMBRE_MODELO,
            pyfunc_predict_fn="predict_proba",
            signature=firma,
            input_example=ejemplo,
        )
        if modelo.registered_model_version is None:
            raise RuntimeError(f"MLflow no devolvio una version para la corrida {run_id}.")

        version = str(modelo.registered_model_version)
        print(f"Run ID de reentrenamiento: {run_id}")
        print(f"Version candidata: {version}")
        print(resultados.to_string(index=False))

        return {
            "run_id": run_id,
            "version": version,
            "comparacion": comparacion,
            "elegibilidad": elegibilidad,
        }


if __name__ == "__main__":
    main()