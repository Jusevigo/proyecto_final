import json
from pathlib import Path

import mlflow.sklearn
import pandas as pd
import pytest
from sklearn.metrics import roc_auc_score


FIXTURES = Path(__file__).resolve().parent / "fixtures"


def test_champion_reproduce_roc_auc_registrado():
    referencia = json.loads(
        (FIXTURES / "metrica_champion.json").read_text(encoding="utf-8")
    )
    muestra = pd.read_csv(FIXTURES / "muestra_holdout.csv")
    modelo = mlflow.sklearn.load_model(str(FIXTURES / "champion"))

    y = muestra["clase_alta"]
    X = muestra.loc[:, list(modelo.feature_names_in_)]
    indice_clase_alta = list(modelo.classes_).index(1)
    probabilidades = modelo.predict_proba(X)[:, indice_clase_alta]

    assert len(muestra) == 805
    assert roc_auc_score(y, probabilidades) == pytest.approx(
        referencia["roc_auc_test"],
        abs=referencia["tolerancia_absoluta"],
        rel=0,
    )