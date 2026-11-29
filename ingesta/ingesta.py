import os
from pathlib import Path

import pandas as pd
import snowflake.connector
import yfinance as yf
import pandas_market_calendars as mcal


SYMBOL = "AAPL"
START_DATE = os.getenv("START_DATE", "2010-07-01")
END_DATE = os.getenv("END_DATE", "2026-10-01")

PROJECT_ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = PROJECT_ROOT / "data" / "raw"
OUTPUT_CSV_PATH = os.getenv("OUTPUT_CSV_PATH")

YAHOO_COLUMNS = {
    "Open": "OPEN",
    "High": "HIGH",
    "Low": "LOW",
    "Close": "CLOSE",
    "Adj Close": "ADJ_CLOSE",
    "Volume": "VOLUME",
}

RAW_SCHEMA_ADDITIONS = (
    ("OPEN", "FLOAT"),
    ("HIGH", "FLOAT"),
    ("LOW", "FLOAT"),
    ("ADJ_CLOSE", "FLOAT"),
    ("VOLUME", "NUMBER(38,0)"),
)


def extract_data():
    """Descarga los precios diarios y el volumen de Yahoo Finance."""

    print(f"Iniciando descarga de datos para {SYMBOL}...")

    data = yf.download(
        SYMBOL,
        start=START_DATE,
        end=END_DATE,
        auto_adjust=False,
        progress=False,
        multi_level_index=False,
        keepna=True
    )

    if data.empty:
        raise ValueError("Yahoo Finance no devolvió datos.")

    missing_columns = sorted(set(YAHOO_COLUMNS) - set(data.columns))
    if missing_columns:
        raise ValueError(
            f"Yahoo Finance no devolvió estas columnas: {missing_columns}"
        )

    result = (
        data.loc[:, list(YAHOO_COLUMNS)]
        .rename(columns=YAHOO_COLUMNS)
        .sort_index()
        .rename_axis("DATE")
        .reset_index()
    )

    result["SYMBOL"] = SYMBOL
    result["SOURCE"] = "Yahoo Finance"

    print(f"Registros descargados: {len(result)}")

    return result

def diagnose_data_quality(data):
    """Diagnostica la calidad de los datos sin modificarlos."""

    print("\n" + "=" * 60)
    print("DIAGNOSTICO DE CALIDAD PREVIO A RAW")
    print("=" * 60)

    total = len(data)

    print(f"Registros recibidos: {total}")
    print(f"Fecha inicial: {data['DATE'].min()}")
    print(f"Fecha final: {data['DATE'].max()}")
    print(f"Fechas distintas: {data['DATE'].nunique()}")

    # 1. Completitud por columna
    print("\n1. VALORES FALTANTES")

    missing = pd.DataFrame({
        "NULOS": data.isna().sum(),
        "PORCENTAJE": data.isna().mean() * 100,
    })

    print(missing.round(4).to_string())

    # 2. Duplicados según el grano accion-fecha
    print("\n2. DUPLICADOS")

    duplicate_mask = data.duplicated(
        subset=["SYMBOL", "DATE"],
        keep=False,
    )

    duplicate_excess = data.duplicated(
        subset=["SYMBOL", "DATE"],
        keep="first",
    ).sum()

    print(f"Registros involucrados: {duplicate_mask.sum()}")
    print(f"Registros duplicados excedentes: {duplicate_excess}")

    if duplicate_mask.any():
        print(data.loc[duplicate_mask].to_string(index=False))

    # 3. Validez de precios y volumen
    print("\n3. VALIDEZ FINANCIERA")

    price_columns = [
        "OPEN", "HIGH", "LOW", "CLOSE", "ADJ_CLOSE"
    ]

    for column in price_columns:
        invalid = (data[column] <= 0).sum()
        print(f"{column} no positivos: {invalid}")

    print(f"Volumen negativo: {(data['VOLUME'] < 0).sum()}")
    print(f"Volumen igual a cero: {(data['VOLUME'] == 0).sum()}")

    # 4. Consistencia entre precios OHLC
    print("\n4. CONSISTENCIA OHLC")

    rules = {
        "HIGH menor que LOW": data["HIGH"] < data["LOW"],
        "HIGH menor que OPEN": data["HIGH"] < data["OPEN"],
        "HIGH menor que CLOSE": data["HIGH"] < data["CLOSE"],
        "LOW mayor que OPEN": data["LOW"] > data["OPEN"],
        "LOW mayor que CLOSE": data["LOW"] > data["CLOSE"],
    }

    for description, mask in rules.items():
        print(f"{description}: {mask.sum()}")

    inconsistent = pd.DataFrame(rules).any(axis=1)

    print(f"Registros con inconsistencias OHLC: {inconsistent.sum()}")

    # 5. Balance de registros
    print("\n5. BALANCE DE REGISTROS")
    print(f"Registros recibidos: {total}")
    print("Registros descartados durante la ingesta: 0")
    print(f"Registros disponibles para RAW: {total}")

    print("=" * 60 + "\n")

def diagnose_trading_calendar(data):
    """Compara las fechas recibidas contra el calendario NASDAQ."""

    print("\n" + "=" * 60)
    print("DIAGNOSTICO DE COMPLETITUD TEMPORAL")
    print("=" * 60)

    calendar = mcal.get_calendar("NASDAQ")

    # Yahoo Finance utiliza una fecha final exclusiva.
    start = pd.Timestamp(START_DATE).normalize()
    end = pd.Timestamp(END_DATE).normalize() - pd.Timedelta(days=1)

    schedule = calendar.schedule(
        start_date=start,
        end_date=end,
    )

    expected_dates = pd.DatetimeIndex(
        schedule.index
    ).normalize()

    observed_dates = pd.DatetimeIndex(
        pd.to_datetime(data["DATE"].dropna())
    ).normalize().unique().sort_values()

    missing_dates = expected_dates.difference(observed_dates)
    unexpected_dates = observed_dates.difference(expected_dates)
    matched_dates = expected_dates.intersection(observed_dates)

    completeness = (
        len(matched_dates) / len(expected_dates) * 100
        if len(expected_dates) > 0
        else float("nan")
    )

    print(f"Fecha inicial solicitada: {start.date()}")
    print(f"Fecha final incluida: {end.date()}")
    print(f"Sesiones bursatiles esperadas: {len(expected_dates)}")
    print(f"Fechas observadas: {len(observed_dates)}")
    print(f"Sesiones coincidentes: {len(matched_dates)}")
    print(f"Sesiones faltantes: {len(missing_dates)}")
    print(f"Fechas inesperadas: {len(unexpected_dates)}")
    print(f"Completitud temporal: {completeness:.4f}%")

    if len(missing_dates) > 0:
        print("\nFechas faltantes:")
        for date in missing_dates:
            print(date.date())

    if len(unexpected_dates) > 0:
        print("\nFechas inesperadas:")
        for date in unexpected_dates:
            print(date.date())

    print("=" * 60 + "\n")

def diagnose_stock_splits(data):
    """Evalua la consistencia de precios alrededor de splits."""

    print("\n" + "=" * 60)
    print("DIAGNOSTICO DE STOCK SPLITS")
    print("=" * 60)

    ticker = yf.Ticker(SYMBOL)
    splits = ticker.splits.copy()

    # Normalizar fechas de eventos corporativos
    splits.index = (
        pd.DatetimeIndex(splits.index)
        .tz_localize(None)
        .normalize()
    )

    start = pd.Timestamp(START_DATE)
    end = pd.Timestamp(END_DATE)

    splits = splits[
        (splits.index >= start) &
        (splits.index < end)
    ]

    print(f"Splits identificados: {len(splits)}")

    prices = data.copy()
    prices["DATE"] = pd.to_datetime(prices["DATE"])
    prices = prices.sort_values("DATE").set_index("DATE")

    prices["RETURN_CLOSE"] = (
        prices["CLOSE"].pct_change(fill_method=None)
    )

    prices["RETURN_ADJ_CLOSE"] = (
        prices["ADJ_CLOSE"].pct_change(fill_method=None)
    )

    for split_date, ratio in splits.items():

        print(f"\nFecha del split: {split_date.date()}")
        print(f"Proporcion: {ratio:g}:1")

        theoretical_return = (1 / ratio - 1) * 100

        print(
            f"Variacion teorica sin ajuste: "
            f"{theoretical_return:.4f}%"
        )

        if split_date not in prices.index:
            print("ADVERTENCIA: fecha no encontrada.")
            continue

        position = prices.index.get_loc(split_date)

        window = prices.iloc[
            max(0, position - 2):position + 3
        ][[
            "CLOSE",
            "ADJ_CLOSE",
            "RETURN_CLOSE",
            "RETURN_ADJ_CLOSE",
        ]].copy()

        window["RETURN_CLOSE"] *= 100
        window["RETURN_ADJ_CLOSE"] *= 100

        print("\nPrecios y rendimientos alrededor del split:")
        print(window.round(4).to_string())

    # Identificar saltos extremos en toda la serie
    print("\nSALTOS EXTREMOS DE PRECIOS")

    extreme_returns = prices[
        prices["RETURN_CLOSE"].abs() >= 0.20
    ]

    print(
        f"Rendimientos absolutos >= 20%: "
        f"{len(extreme_returns)}"
    )

    if not extreme_returns.empty:
        print(
            extreme_returns[[
                "CLOSE",
                "RETURN_CLOSE",
                "RETURN_ADJ_CLOSE",
            ]].to_string()
        )

    print("=" * 60 + "\n")

def save_raw_csv(data):
    """Guarda los datos extraídos como archivo CSV."""

    if OUTPUT_CSV_PATH:
        output_path = Path(OUTPUT_CSV_PATH)
    else:
        output_path = RAW_DIR / "aapl_daily.csv"

    output_path.parent.mkdir(parents=True, exist_ok=True)
    data.to_csv(output_path, index=False)

    print(f"Archivo CSV guardado en: {output_path}")


def load_to_snowflake(data):
    """Carga los registros en RAW utilizando staging y MERGE."""

    print("Conectando con Snowflake...")

    conn = snowflake.connector.connect(
        account=os.environ["SNOWFLAKE_ACCOUNT"],
        user=os.environ["SNOWFLAKE_USER"],
        password=os.environ["SNOWFLAKE_PASSWORD"],
        role=os.environ["SNOWFLAKE_ROLE"],
        warehouse=os.environ["SNOWFLAKE_WAREHOUSE"],
        database=os.environ["SNOWFLAKE_DATABASE"],
        schema=os.environ["SNOWFLAKE_SCHEMA"],
    )

    cursor = conn.cursor()

    try:
        # Crear la tabla en una instalación nueva.
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS PSET2_DB.RAW.AAPL_DAILY (
                SYMBOL VARCHAR(10),
                DATE DATE,
                CLOSE FLOAT,
                SOURCE VARCHAR(100),
                INGESTED_AT TIMESTAMP_NTZ(9),
                OPEN FLOAT,
                HIGH FLOAT,
                LOW FLOAT,
                ADJ_CLOSE FLOAT,
                VOLUME NUMBER(38,0)
            )
        """)

        # Agregar las columnas a las instalaciones que usaban solo CLOSE.
        for column, data_type in RAW_SCHEMA_ADDITIONS:
            cursor.execute(
                "ALTER TABLE PSET2_DB.RAW.AAPL_DAILY "
                f"ADD COLUMN IF NOT EXISTS {column} {data_type}"
            )

        cursor.execute("""
            CREATE OR REPLACE TEMPORARY TABLE AAPL_DAILY_STAGE
            LIKE PSET2_DB.RAW.AAPL_DAILY
        """)

        rows = [
            (
                row.SYMBOL,
                pd.Timestamp(row.DATE).date(),
                None if pd.isna(row.CLOSE) else float(row.CLOSE),
                row.SOURCE,
                None if pd.isna(row.OPEN) else float(row.OPEN),
                None if pd.isna(row.HIGH) else float(row.HIGH),
                None if pd.isna(row.LOW) else float(row.LOW),
                None if pd.isna(row.ADJ_CLOSE) else float(row.ADJ_CLOSE),
                None if pd.isna(row.VOLUME) else int(row.VOLUME),
            )
            for row in data.itertuples(index=False)
        ]

        cursor.executemany("""
            INSERT INTO AAPL_DAILY_STAGE (
                SYMBOL, DATE, CLOSE, SOURCE,
                OPEN, HIGH, LOW, ADJ_CLOSE, VOLUME, INGESTED_AT
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, CURRENT_TIMESTAMP())
        """, rows)

        print(f"Registros cargados en staging: {len(rows)}")

        cursor.execute("""
            MERGE INTO PSET2_DB.RAW.AAPL_DAILY AS target
            USING AAPL_DAILY_STAGE AS source
                ON target.SYMBOL = source.SYMBOL
                AND target.DATE = source.DATE

            WHEN MATCHED THEN UPDATE SET
                target.CLOSE = source.CLOSE,
                target.SOURCE = source.SOURCE,
                target.OPEN = source.OPEN,
                target.HIGH = source.HIGH,
                target.LOW = source.LOW,
                target.ADJ_CLOSE = source.ADJ_CLOSE,
                target.VOLUME = source.VOLUME,
                target.INGESTED_AT = source.INGESTED_AT

            WHEN NOT MATCHED THEN INSERT (
                SYMBOL, DATE, CLOSE, SOURCE,
                OPEN, HIGH, LOW, ADJ_CLOSE, VOLUME, INGESTED_AT
            )
            VALUES (
                source.SYMBOL, source.DATE, source.CLOSE, source.SOURCE,
                source.OPEN, source.HIGH, source.LOW, source.ADJ_CLOSE,
                source.VOLUME, source.INGESTED_AT
            )
        """)

        conn.commit()
        print("MERGE ejecutado correctamente.")

        cursor.execute("SELECT COUNT(*) FROM PSET2_DB.RAW.AAPL_DAILY")
        total = cursor.fetchone()[0]

        print(f"Total de registros en Snowflake RAW: {total}")

    finally:
        cursor.close()
        conn.close()


def main():
    data = extract_data()

    diagnose_data_quality(data)

    diagnose_trading_calendar(data)

    diagnose_stock_splits(data)

    save_raw_csv(data)

    if data.duplicated(subset=["SYMBOL", "DATE"]).any():
        raise ValueError(
            "Se detectaron claves duplicadas. "
            "Los registros originales se conservaron en el CSV. "
            "Se interrumpe la carga para evitar un MERGE ambiguo."
        )

    load_to_snowflake(data)

    print("Proceso de ingesta finalizado correctamente.")


if __name__ == "__main__":
    main()