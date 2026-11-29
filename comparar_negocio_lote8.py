import json

import numpy as np
import pandas as pd

from evaluar_challenger_lote8 import (
    CORTE,
    DIRECTORIO,
    ESCENARIOS,
    FEATURES,
    UMBRAL_ALERTA,
    ajustar_challenger,
    leer_evaluacion,
)
from evaluar_negocio import CAPITAL_INICIAL, HORIZONTE, max_drawdown
from preparar_lotes import leer_obt


COSTO_BPS = 0.0
SALIDA = DIRECTORIO / "comparacion_negocio_lote8.csv"


def evaluar_politica(probabilidades, retornos):
    alertas = probabilidades.ge(UMBRAL_ALERTA)
    vigentes = alertas.rolling(HORIZONTE, min_periods=1).max().astype(bool)
    exposicion = pd.Series(np.where(vigentes, 0.75, 1.0), index=retornos.index)
    previa = exposicion.shift(1, fill_value=1.0)
    costos = exposicion.sub(previa).abs() * COSTO_BPS / 10_000
    retorno_neto = exposicion.mul(retornos).sub(costos)
    capital = CAPITAL_INICIAL * (1 + retorno_neto).cumprod()

    return {
        "alertas": int(alertas.sum()),
        "capital_final_usd": float(capital.iloc[-1]),
        "rendimiento_pct": float(100 * (capital.iloc[-1] / CAPITAL_INICIAL - 1)),
        "mdd_pct": float(max_drawdown(capital, CAPITAL_INICIAL)),
    }


def main(pipeline=None, evaluacion=None):
    if evaluacion is None:
        evaluacion = leer_evaluacion()

    evaluacion = evaluacion.copy()
    evaluacion["fecha_sesion"] = pd.to_datetime(evaluacion["fecha_sesion"])

    if pipeline is None:
        pipeline = ajustar_challenger()

    obt = leer_obt().sort_values("TRADE_DATE").set_index("TRADE_DATE")
    precios = obt["ADJ_CLOSE_PRICE"].astype(float)
    retorno_siguiente = precios.pct_change(fill_method=None).shift(-1)
    fecha_siguiente = precios.index.to_series().shift(-1)

    resultados = []
    fechas_original = None

    for escenario in ESCENARIOS:
        lote = (
            evaluacion.loc[evaluacion["escenario"].eq(escenario)]
            .sort_values("fecha_sesion")
            .set_index("fecha_sesion")
        )
        if len(lote) != 95 or not lote.index.is_unique:
            raise ValueError(f"Se esperaban 95 sesiones unicas para {escenario}.")

        if fechas_original is None:
            fechas_original = lote.index
        elif not lote.index.equals(fechas_original):
            raise ValueError("Los escenarios deben usar exactamente las mismas fechas.")

        retornos = retorno_siguiente.reindex(lote.index)
        siguientes = fecha_siguiente.reindex(lote.index)
        if (
            not np.isfinite(retornos.to_numpy()).all()
            or siguientes.isna().any()
            or siguientes.gt(pd.Timestamp(CORTE)).any()
        ):
            raise ValueError("Hay retornos faltantes o posteriores al corte.")

        entradas = pd.DataFrame(
            [json.loads(valor) for valor in lote["caracteristicas"]],
            columns=FEATURES,
            index=lote.index,
        ).astype({"MES": "int32"})

        probabilidades_challenger = pd.Series(
            pipeline.predict_proba(entradas)[:, 1],
            index=lote.index,
        )
        champion = evaluar_politica(
            lote["probabilidad_champion"].astype(float), retornos
        )
        challenger = evaluar_politica(probabilidades_challenger, retornos)
        buy_hold = evaluar_politica(pd.Series(0.0, index=lote.index), retornos)

        resultados.append({
            "escenario": escenario,
            "sesiones": len(lote),
            "costo_bps": COSTO_BPS,
            "alertas_champion": champion["alertas"],
            "alertas_challenger": challenger["alertas"],
            "capital_champion_usd": champion["capital_final_usd"],
            "capital_challenger_usd": challenger["capital_final_usd"],
            "capital_buy_hold_usd": buy_hold["capital_final_usd"],
            "mejora_challenger_usd": (
                challenger["capital_final_usd"] - champion["capital_final_usd"]
            ),
            "mdd_champion_pct": champion["mdd_pct"],
            "mdd_challenger_pct": challenger["mdd_pct"],
            "mdd_buy_hold_pct": buy_hold["mdd_pct"],
        })

    tabla = pd.DataFrame(resultados)
    SALIDA.parent.mkdir(parents=True, exist_ok=True)
    tabla.to_csv(SALIDA, index=False)
    print(tabla.round(4).to_string(index=False))
    print(f"Resultados: {SALIDA.resolve()}")
    return tabla


if __name__ == "__main__":
    main()