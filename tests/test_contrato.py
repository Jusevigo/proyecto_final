import json
from pathlib import Path
from unittest.mock import Mock
from uuid import UUID

import numpy as np
import pytest
from fastapi.testclient import TestClient

from api import main


RUTA_SOLICITUD = (
    Path(__file__).resolve().parents[1]
    / "docs"
    / "ejemplos"
    / "solicitud_predecir.json"
)


@pytest.fixture
def solicitud():
    return json.loads(RUTA_SOLICITUD.read_text(encoding="utf-8-sig"))


@pytest.fixture
def cliente(monkeypatch):
    modelo = Mock()
    modelo.predict.return_value = np.array([[0.84, 0.16]])

    monkeypatch.setattr(main.app.state, "modelo", modelo, raising=False)
    monkeypatch.setattr(
        main.app.state,
        "info_modelo",
        {
            "nombre": main.NOMBRE_MODELO,
            "version": 1,
            "alias": "champion",
            "run_id": "run-de-prueba",
        },
        raising=False,
    )
    monkeypatch.setattr(main, "UMBRAL_ALERTA", 0.90)
    monkeypatch.setattr(main, "registrar_prediccion", Mock())

    return TestClient(main.app), modelo


def test_solicitud_valida_devuelve_200(cliente, solicitud):
    http, modelo = cliente

    respuesta = http.post("/predecir", json=solicitud)

    assert respuesta.status_code == 200
    salida = respuesta.json()
    UUID(salida.pop("id_prediccion"))
    assert salida == {
        "probabilidad": 0.16,
        "alerta": False,
        "decision": "no_emitir_alerta",
        "exposicion_recomendada": None,
        "sesiones_de_reduccion": 0,
        "version_modelo": 1,
    }
    modelo.predict.assert_called_once()


@pytest.mark.parametrize(
    ("caso", "campo"),
    [
        ("campo_faltante", ["body", "caracteristicas", "VOL_HIST_20"]),
        ("tipo_incorrecto", ["body", "caracteristicas", "VOL_HIST_20"]),
        ("categoria_desconocida", ["body", "caracteristicas", "MES"]),
    ],
)
def test_solicitud_invalida_devuelve_422(cliente, solicitud, caso, campo):
    http, modelo = cliente
    caracteristicas = solicitud["caracteristicas"]

    if caso == "campo_faltante":
        del caracteristicas["VOL_HIST_20"]
    elif caso == "tipo_incorrecto":
        caracteristicas["VOL_HIST_20"] = "volatilidad"
    else:
        caracteristicas["MES"] = 13

    respuesta = http.post("/predecir", json=solicitud)

    assert respuesta.status_code == 422
    assert campo in [error["loc"] for error in respuesta.json()["detail"]]
    modelo.predict.assert_not_called()