from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from api import main
from api.esquemas import CaracteristicasPrediccion


@pytest.mark.parametrize(
    ("probabilidad", "decision_esperada", "exposicion_esperada", "sesiones"),
    [
        (0.89, "no_emitir_alerta", None, 0),
        (0.90, "reducir_exposicion", 0.75, 5),
    ],
)
def test_predecir_aplica_umbral_y_registra(
    monkeypatch, probabilidad, decision_esperada, exposicion_esperada, sesiones
):
    modelo = Mock()
    modelo.predict.return_value = main.pd.DataFrame(
        [[1 - probabilidad, probabilidad]]
    ).to_numpy()
    info_modelo = {
        "nombre": main.NOMBRE_MODELO,
        "version": 2,
        "alias": "champion",
        "run_id": "run-de-prueba",
    }
    registrar = Mock()

    monkeypatch.setattr(main.app.state, "modelo", modelo, raising=False)
    monkeypatch.setattr(main.app.state, "info_modelo", info_modelo, raising=False)
    monkeypatch.setattr(main, "registrar_prediccion", registrar)
    assert main.UMBRAL_ALERTA == 0.90

    caracteristicas = dict.fromkeys(CaracteristicasPrediccion.model_fields, 0.0)
    caracteristicas["MES"] = 9

    cliente = TestClient(main.app)
    respuesta = cliente.post(
        "/predecir",
        json={
            "simbolo": "AAPL",
            "fecha_sesion": "2026-09-23",
            "caracteristicas": caracteristicas,
        },
    )

    assert respuesta.status_code == 200
    salida = respuesta.json()
    assert salida["probabilidad"] == probabilidad
    assert salida["decision"] == decision_esperada
    assert salida["exposicion_recomendada"] == exposicion_esperada
    assert salida["sesiones_de_reduccion"] == sesiones
    assert salida["version_modelo"] == 2
    assert salida["id_prediccion"]

    registrar.assert_called_once()
    solicitud, salida_registrada, modelo_registrado, latencia_ms = registrar.call_args.args
    assert solicitud.simbolo == "AAPL"
    assert salida_registrada == salida
    assert modelo_registrado == info_modelo
    assert latencia_ms >= 0