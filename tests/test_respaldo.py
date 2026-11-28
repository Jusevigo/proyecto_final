import json
from pathlib import Path
from unittest.mock import Mock
from uuid import UUID

from fastapi.testclient import TestClient

from api import main


RUTA_SOLICITUD = (
    Path(__file__).resolve().parents[1]
    / "docs"
    / "ejemplos"
    / "solicitud_predecir.json"
)


def test_predecir_usa_buy_and_hold_si_champion_no_carga(monkeypatch):
    solicitud = json.loads(RUTA_SOLICITUD.read_text(encoding="utf-8-sig"))

    cliente_mlflow = Mock()
    cliente_mlflow.get_model_version_by_alias.side_effect = RuntimeError(
        "Champion no disponible en esta prueba"
    )
    registrar = Mock()

    monkeypatch.setattr(main, "MlflowClient", Mock(return_value=cliente_mlflow))
    monkeypatch.setattr(main.mlflow, "set_tracking_uri", Mock())
    monkeypatch.setattr(main.mlflow, "set_registry_uri", Mock())
    monkeypatch.setattr(main, "registrar_prediccion", registrar)

    with TestClient(main.app) as cliente:
        salud = cliente.get("/salud")
        respuesta = cliente.post("/predecir", json=solicitud)

    cliente_mlflow.get_model_version_by_alias.assert_called_once_with(
        main.NOMBRE_MODELO, main.ALIAS
    )
    assert salud.status_code == 503
    assert salud.json()["modelo_cargado"] is False

    assert respuesta.status_code == 200
    salida = respuesta.json()
    UUID(salida["id_prediccion"])
    assert salida["respaldo"] is True
    assert salida["probabilidad"] is None
    assert salida["alerta"] is False
    assert salida["decision"] == "mantener_exposicion"
    assert salida["exposicion_recomendada"] == 1.0
    assert salida["sesiones_de_reduccion"] == 0
    assert salida["version_modelo"] is None

    registrar.assert_called_once()
    solicitud_auditada, salida_auditada, origen, latencia_ms = registrar.call_args.args
    assert solicitud_auditada.model_dump(mode="json") == solicitud
    assert salida_auditada == salida
    assert origen == {"nombre": "buy_and_hold", "version": None, "run_id": None}
    assert latencia_ms >= 0