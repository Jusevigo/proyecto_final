from pathlib import Path

import pandas as pd
import pandas_market_calendars as mcal


PROJECT_ROOT = Path(__file__).resolve().parents[1]

OUTPUT_PATH = (
    PROJECT_ROOT
    / "dbt"
    / "seeds"
    / "nasdaq_trading_calendar.csv"
)

START_DATE = "2010-07-01"
END_DATE = "2027-12-31"


def generate_calendar():

    nasdaq = mcal.get_calendar("NASDAQ")

    schedule = nasdaq.schedule(
        start_date=START_DATE,
        end_date=END_DATE
    )

    calendar = pd.DataFrame({
        "TRADE_DATE": schedule.index.strftime("%Y-%m-%d")
    })

    OUTPUT_PATH.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    calendar.to_csv(OUTPUT_PATH, index=False)

    print("CALENDARIO BURSATIL NASDAQ")
    print(f"Sesiones generadas: {len(calendar)}")
    print(f"Primera sesion: {calendar['TRADE_DATE'].min()}")
    print(f"Ultima sesion: {calendar['TRADE_DATE'].max()}")
    print(f"Fechas duplicadas: {calendar['TRADE_DATE'].duplicated().sum()}")
    print(f"Archivo generado: {OUTPUT_PATH}")

    historical = calendar[
        calendar["TRADE_DATE"] < "2026-10-01"
    ]

    print(
        f"Sesiones del periodo historico: {len(historical)}"
    )


if __name__ == "__main__":
    generate_calendar()