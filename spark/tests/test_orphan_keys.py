from pyspark.sql import SparkSession

spark = (
    SparkSession.builder
    .appName("Test-Orphan-Keys")
    .master("local[2]")
    .getOrCreate()
)

spark.sparkContext.setLogLevel("ERROR")

try:
    # Dimensiones sintéticas
    dim_date = spark.createDataFrame(
        [(20260928,), (20260929,)],
        ["DATE_KEY"]
    )

    dim_symbol = spark.createDataFrame(
        [(1, "AAPL")],
        ["SYMBOL_KEY", "SYMBOL"]
    )

    # Tabla de hechos sin errores
    fact_valid = spark.createDataFrame(
        [(20260928, 1), (20260929, 1)],
        ["DATE_KEY", "SYMBOL_KEY"]
    )

    # Tabla de hechos con claves huérfanas
    fact_invalid = spark.createDataFrame(
        [
            (20260928, 1),
            (20260929, 1),
            (20260930, 1),
            (20260928, 2),
            (20260930, 2)
        ],
        ["DATE_KEY", "SYMBOL_KEY"]
    )

    def detect_orphans(fact):

        orphan_dates = fact.join(
            dim_date.select("DATE_KEY"),
            on="DATE_KEY",
            how="left_anti"
        )

        orphan_symbols = fact.join(
            dim_symbol.select("SYMBOL_KEY"),
            on="SYMBOL_KEY",
            how="left_anti"
        )

        return orphan_dates, orphan_symbols

    # Caso 1: datos válidos
    print("\n=== CASO 1: DATOS VALIDOS ===")

    dates, symbols = detect_orphans(fact_valid)

    total_dates = dates.count()
    total_symbols = symbols.count()

    print(f"Huerfanos DIM_DATE: {total_dates}")
    print(f"Huerfanos DIM_SYMBOL: {total_symbols}")

    assert total_dates == 0
    assert total_symbols == 0

    print("CASO 1: PASS")

    # Caso 2: datos con claves huérfanas
    print("\n=== CASO 2: DATOS INVALIDOS ===")

    dates, symbols = detect_orphans(fact_invalid)

    total_dates = dates.count()
    total_symbols = symbols.count()

    print(f"Huerfanos DIM_DATE: {total_dates}")
    print(f"Huerfanos DIM_SYMBOL: {total_symbols}")

    dates.show(truncate=False)
    symbols.show(truncate=False)

    assert total_dates == 2
    assert total_symbols == 2

    print("CASO 2: PASS")

    print("\nTODAS LAS PRUEBAS SUPERADAS")

finally:
    spark.stop()