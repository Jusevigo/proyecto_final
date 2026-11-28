import argparse
from pathlib import Path

import pandas as pd

from preparar_lotes import leer_obt


DIRECTORIO = Path(__file__).resolve().parent / "salidas" / "lotes"
CAPITAL_INICIAL = 10_000.0
HORIZONTE = 5
CLAVES = ["lote", "fecha_sesion"]


def max_drawdown(capital, capital_inicio):
    trayectoria = pd.concat(
        [pd.Series([capital_inicio]), capital.reset_index(drop=True)],
        ignore_index=True,
    )
    return 100 * (1 - trayectoria.div(trayectoria.cummax())).max()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--costo-bps",
        type=float,
        default=0.0,
        help="Puntos básicos por unidad de exposición negociada.",
    )
    args = parser.parse_args()
    if not 0 <= args.costo_bps < 10_000:
        parser.error("--costo-bps debe estar entre 0 y menos de 10000.")

    archivos = sorted(DIRECTORIO.glob("predicciones_lote_*.csv"))
    if not archivos:
        raise SystemExit("Ejecuta primero ejecutar_lote.py.")

    predicciones = pd.concat(
        [pd.read_csv(archivo, parse_dates=["fecha_sesion"]) for archivo in archivos],
        ignore_index=True,
    ).sort_values("fecha_sesion")

    entradas = pd.read_csv(
        DIRECTORIO / "entradas.csv", usecols=CLAVES, parse_dates=["fecha_sesion"]
    ).sort_values("fecha_sesion")

    # Se admite una ejecución parcial, siempre que empiece en la primera sesión.
    esperadas = entradas.head(len(predicciones)).reset_index(drop=True)
    observadas = predicciones[CLAVES].reset_index(drop=True)
    if predicciones.empty or not esperadas.equals(observadas):
        raise SystemExit("Faltan sesiones intermedias o hay fechas duplicadas.")

    if predicciones[["run_id", "version_modelo"]].drop_duplicates().shape[0] != 1:
        raise SystemExit("El backtest requiere una sola versión y corrida del modelo.")

    alertas = predicciones["alerta"].astype(str).str.lower().map(
        {"true": True, "false": False}
    )
    if alertas.isna().any():
        raise SystemExit("Hay valores inválidos en la columna alerta.")

    obt = leer_obt().sort_values("TRADE_DATE").set_index("TRADE_DATE")
    precios = obt["ADJ_CLOSE_PRICE"].astype(float)
    retorno_siguiente = precios.pct_change(fill_method=None).shift(-1)

    datos = predicciones.copy()
    datos["retorno_siguiente"] = datos["fecha_sesion"].map(retorno_siguiente)
    if datos["retorno_siguiente"].isna().any():
        raise SystemExit("Falta el rendimiento de la siguiente sesión en la OBT.")

    alerta_vigente = alertas.rolling(HORIZONTE, min_periods=1).max().astype(bool)
    datos["exposicion"] = 1.0
    datos.loc[alerta_vigente, "exposicion"] = 0.75

    exposicion_previa = datos["exposicion"].shift(1, fill_value=1.0)
    costo = datos["exposicion"].sub(exposicion_previa).abs() * args.costo_bps / 10_000
    retorno_neto = datos["exposicion"] * datos["retorno_siguiente"] - costo

    datos["capital_alertas"] = CAPITAL_INICIAL * (1 + retorno_neto).cumprod()
    datos["capital_buy_hold"] = CAPITAL_INICIAL * (
        1 + datos["retorno_siguiente"]
    ).cumprod()

    resumen = []
    inicio_alertas = inicio_buy_hold = CAPITAL_INICIAL

    for lote, filas in datos.groupby("lote", sort=True):
        fin_alertas = filas["capital_alertas"].iloc[-1]
        fin_buy_hold = filas["capital_buy_hold"].iloc[-1]
        resumen.append({
            "lote": lote,
            "sesiones": len(filas),
            "capital_alertas_usd": fin_alertas,
            "capital_buy_hold_usd": fin_buy_hold,
            "diferencia_acumulada_usd": fin_alertas - fin_buy_hold,
            "rendimiento_lote_alertas_pct": 100 * (fin_alertas / inicio_alertas - 1),
            "rendimiento_lote_buy_hold_pct": 100 * (fin_buy_hold / inicio_buy_hold - 1),
            "mdd_lote_alertas_pct": max_drawdown(filas["capital_alertas"], inicio_alertas),
            "mdd_lote_buy_hold_pct": max_drawdown(filas["capital_buy_hold"], inicio_buy_hold),
        })
        inicio_alertas, inicio_buy_hold = fin_alertas, fin_buy_hold

    tabla = pd.DataFrame(resumen)
    tabla.to_csv(DIRECTORIO / "negocio_por_lote.csv", index=False)
    datos.to_csv(DIRECTORIO / "trayectoria_capital.csv", index=False)

    print(tabla.round(2).to_string(index=False))
    for columna in ("capital_alertas", "capital_buy_hold"):
        mdd = max_drawdown(datos[columna], CAPITAL_INICIAL)
        print(f"MDD global {columna}: {mdd:.2f} %")


if __name__ == "__main__":
    main()