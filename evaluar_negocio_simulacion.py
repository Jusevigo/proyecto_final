from pathlib import Path

import numpy as np
import pandas as pd

from api.auditoria import abrir_conexion
from evaluar_negocio import CAPITAL_INICIAL, HORIZONTE, max_drawdown
from preparar_lotes import leer_obt


RUN_ID_CHAMPION = "a8e534f4bdb442e784182ef2aa660bf8"
COSTO_BPS = 0.0
DIRECTORIO = Path("salidas") / "lotes"
SESIONES_ESPERADAS = {1: 101, 2: 101, 3: 101, 4: 101, 5: 101, 6: 100, 7: 100, 8: 100}

SQL_PREDICCIONES = """
    SELECT
        e.LOTE,
        e.FECHA_SESION,
        p.ID_PREDICCION,
        p.SALIDA:"alerta"::BOOLEAN AS ALERTA
    FROM PSET2_DB.OBT.LOTES_ENTRADAS e
    LEFT JOIN PSET2_DB.OBT.PREDICCIONES p
      ON p.SIMBOLO = e.SIMBOLO
     AND p.FECHA_SESION = e.FECHA_SESION
     AND p.ENTRADA:"_simulacion":"lote"::NUMBER = e.LOTE
     AND p.ENTRADA:"_simulacion":"escenario"::STRING = 'original_v1'
     AND p.VERSION_MODELO = 1
     AND p.RUN_ID = %s
    WHERE e.SIMBOLO = 'AAPL' AND e.LOTE BETWEEN 1 AND 8
    ORDER BY e.FECHA_SESION
"""


def cargar_predicciones():
    with abrir_conexion() as conexion, conexion.cursor() as cursor:
        cursor.execute(SQL_PREDICCIONES, (RUN_ID_CHAMPION,))
        filas = cursor.fetchall()

    datos = pd.DataFrame(
        filas, columns=["lote", "fecha_sesion", "id_prediccion", "alerta"]
    )
    conteos = datos.groupby("lote").size().to_dict()
    if conteos != SESIONES_ESPERADAS or datos["fecha_sesion"].duplicated().any():
        raise ValueError("La cobertura de los lotes no coincide con las 805 sesiones.")
    if datos[["id_prediccion", "alerta"]].isna().any().any():
        raise ValueError("Falta al menos una prediccion auditada o su decision.")

    datos["fecha_sesion"] = pd.to_datetime(datos["fecha_sesion"])
    return datos.sort_values("fecha_sesion").reset_index(drop=True)


def calcular_trayectoria(datos):
    obt = leer_obt().sort_values("TRADE_DATE").set_index("TRADE_DATE")
    precios = obt["ADJ_CLOSE_PRICE"].astype(float)
    retorno_siguiente = precios.pct_change(fill_method=None).shift(-1)
    fecha_siguiente = precios.index.to_series().shift(-1)

    datos["fecha_retorno"] = datos["fecha_sesion"].map(fecha_siguiente)
    datos["retorno_siguiente"] = datos["fecha_sesion"].map(retorno_siguiente)
    if (
        datos["fecha_retorno"].isna().any()
        or not np.isfinite(datos["retorno_siguiente"].to_numpy()).all()
    ):
        raise ValueError("Faltan retornos de la siguiente sesion en la OBT.")

    alerta_vigente = (
        datos["alerta"].astype(int).rolling(HORIZONTE, min_periods=1).max().eq(1)
    )
    datos["exposicion"] = np.where(alerta_vigente, 0.75, 1.0)
    exposicion_previa = datos["exposicion"].shift(1, fill_value=1.0)
    costo = datos["exposicion"].sub(exposicion_previa).abs() * COSTO_BPS / 10_000

    retorno_neto = datos["exposicion"] * datos["retorno_siguiente"] - costo
    datos["capital_alertas"] = CAPITAL_INICIAL * (1 + retorno_neto).cumprod()
    datos["capital_buy_hold"] = (
        CAPITAL_INICIAL * (1 + datos["retorno_siguiente"]).cumprod()
    )


def resumir_lotes(datos):
    resumen = []
    inicio_alertas = inicio_buy_hold = CAPITAL_INICIAL

    for lote, filas in datos.groupby("lote", sort=True):
        fin_alertas = filas["capital_alertas"].iloc[-1]
        fin_buy_hold = filas["capital_buy_hold"].iloc[-1]
        resumen.append({
            "lote": lote,
            "sesiones": len(filas),
            "alertas": int(filas["alerta"].sum()),
            "capital_alertas_usd": fin_alertas,
            "capital_buy_hold_usd": fin_buy_hold,
            "diferencia_acumulada_usd": fin_alertas - fin_buy_hold,
            "rendimiento_lote_alertas_pct": 100 * (fin_alertas / inicio_alertas - 1),
            "rendimiento_lote_buy_hold_pct": 100 * (fin_buy_hold / inicio_buy_hold - 1),
            "mdd_lote_alertas_pct": max_drawdown(filas["capital_alertas"], inicio_alertas),
            "mdd_lote_buy_hold_pct": max_drawdown(filas["capital_buy_hold"], inicio_buy_hold),
            "reentrenamiento": "challenger_v4_rechazado" if lote == 8 else "",
        })
        inicio_alertas, inicio_buy_hold = fin_alertas, fin_buy_hold

    return pd.DataFrame(resumen)


def main():
    datos = cargar_predicciones()
    calcular_trayectoria(datos)
    tabla = resumir_lotes(datos)

    DIRECTORIO.mkdir(parents=True, exist_ok=True)
    tabla.to_csv(DIRECTORIO / "negocio_por_lote_auditado.csv", index=False)
    datos.to_csv(DIRECTORIO / "trayectoria_capital_auditada.csv", index=False)

    print(tabla.round(4).to_string(index=False))
    print(f"\nSesiones: {len(datos)} | Alertas: {int(datos['alerta'].sum())}")
    print(f"Costo base: {COSTO_BPS:g} puntos basicos")
    for columna in ("capital_alertas", "capital_buy_hold"):
        capital = datos[columna].iloc[-1]
        rendimiento = 100 * (capital / CAPITAL_INICIAL - 1)
        mdd = max_drawdown(datos[columna], CAPITAL_INICIAL)
        print(
            f"{columna}: capital final USD {capital:.2f}, "
            f"rendimiento {rendimiento:.4f} %, MDD global {mdd:.4f} %"
        )


if __name__ == "__main__":
    main()