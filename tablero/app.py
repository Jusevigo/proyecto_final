from pathlib import Path

import pandas as pd
import streamlit as st


DOCS = Path("/app/docs")
RUN_ID = "a8e534f4bdb442e784182ef2aa660bf8"
ESCENARIOS = ("original_v1", "deriva_vol_hist_20_x2")
RUN_CHALLENGER_V4 = "4b23726468fe4a7798f83573f5ece01c"


@st.cache_data
def leer_csv(nombre):
    return pd.read_csv(DOCS / nombre)


def filtrar_auditoria(tabla):
    return tabla.loc[
        tabla["RUN_ID"].eq(RUN_ID)
        & tabla["VERSION_MODELO"].eq(1)
        & tabla["SIMBOLO"].eq("AAPL")
        & tabla["ESCENARIO"].isin(ESCENARIOS)
    ].copy()


def por_lote(datos, escenario, lote):
    return datos.loc[
        datos["escenario"].eq(escenario) & datos["lote"].eq(lote)
    ]


def mostrar_tabla(tabla):
    st.dataframe(tabla.round(4), hide_index=True)


st.set_page_config(page_title="Monitoreo AAPL", layout="wide")
st.title("Monitoreo de la simulación de AAPL")
st.caption("Evidencia auditada · Champion versión 1 · Ocho lotes originales")

monitoreo = filtrar_auditoria(leer_csv("monitoreo.csv"))
alertas = filtrar_auditoria(leer_csv("alertas.csv"))
telemetria = leer_csv("telemetria_batch_por_lote.csv")
modelo = leer_csv("modelo_por_lote.csv")
calidad = leer_csv("calidad_por_feature.csv")
negocio = leer_csv("negocio_por_lote_auditado.csv").sort_values("lote")
reentrenamientos = leer_csv("reentrenamientos.csv")

escenario = st.sidebar.selectbox("Escenario", ESCENARIOS)
lotes = sorted(
    monitoreo.loc[monitoreo["ESCENARIO"].eq(escenario), "LOTE"].unique()
)
lote = st.sidebar.selectbox("Lote", lotes, index=len(lotes) - 1)

metricas_lote = monitoreo.loc[
    monitoreo["ESCENARIO"].eq(escenario) & monitoreo["LOTE"].eq(lote)
]
alertas_lote = alertas.loc[
    alertas["ESCENARIO"].eq(escenario) & alertas["LOTE"].eq(lote)
]
sistema_lote = por_lote(telemetria, escenario, lote)

st.header(f"Lote {lote} · {escenario}")

if lote == 8:
    st.info(
        "Reentrenamiento al cierre del lote 8: challenger v4 rechazado. "
        "El champion permaneció en la versión 1."
    )

st.subheader("Sistema")
if sistema_lote.empty:
    st.warning("No hay telemetría para este corte.")
else:
    fila = sistema_lote.iloc[0]
    volumen, p50, p95, errores = st.columns(4)
    volumen.metric("Solicitudes", int(fila["solicitudes"]))
    p50.metric("Latencia p50", f'{fila["p50_ms"] / 1000:.2f} s')
    p95.metric("Latencia p95", f'{fila["p95_ms"] / 1000:.2f} s')
    errores.metric(
        "Tasas 4xx / 5xx",
        f'{fila["tasa_4xx_pct"]:.1f} % / {fila["tasa_5xx_pct"]:.1f} %',
    )
    st.caption(
        "Medición del lado de FastAPI al recuperar lotes auditados. "
        "Los percentiles se basan en tres o cuatro solicitudes por caso."
    )

st.subheader("Modelo y deriva")
mostrar_tabla(por_lote(modelo, escenario, lote))

metricas_grafico = monitoreo.loc[
    (
        monitoreo["METRICA"].eq("psi")
        & monitoreo["FEATURE"].eq("VOL_HIST_20")
    )
    | monitoreo["METRICA"].eq("roc_auc")
]
for metrica, titulo in (
    ("psi", "PSI de VOL_HIST_20 por lote"),
    ("roc_auc", "ROC-AUC al cierre por lote"),
):
    serie = metricas_grafico.loc[metricas_grafico["METRICA"].eq(metrica)]
    grafico = serie.pivot(index="LOTE", columns="ESCENARIO", values="VALOR")
    grafico["Umbral"] = serie["UMBRAL"].dropna().iloc[0]
    st.write(titulo)
    st.line_chart(grafico)

if metricas_lote.loc[metricas_lote["METRICA"].eq("roc_auc"), "VALOR"].isna().any():
    st.caption("ROC-AUC no evaluable al cierre: las etiquetas tienen una sola clase.")

st.subheader("Calidad de las entradas auditadas")
mostrar_tabla(por_lote(calidad, escenario, lote))

st.subheader("Alertas del lote")
if alertas_lote.empty:
    st.write("Sin alertas registradas.")
else:
    columnas = [
        "TIPO_ALERTA", "FEATURE", "VALOR", "UMBRAL",
        "SEVERIDAD", "DESTINATARIO", "ACCION",
    ]
    mostrar_tabla(alertas_lote[columnas])

st.subheader("Negocio · lotes originales")
st.line_chart(
    negocio.set_index("lote")[["capital_alertas_usd", "capital_buy_hold_usd"]]
)
mostrar_tabla(negocio[[
    "lote", "capital_alertas_usd", "capital_buy_hold_usd",
    "diferencia_acumulada_usd", "reentrenamiento",
]].fillna({"reentrenamiento": ""}))

st.subheader("Revisión humana del challenger v4")
decision = reentrenamientos.loc[
    reentrenamientos["run_id"].eq(RUN_CHALLENGER_V4),
    ["run_id", "tags.fase", "tags.decision_promocion"],
]
mostrar_tabla(decision)