WITH standardized AS (

    SELECT
        UPPER(NULLIF(TRIM(SYMBOL), '')) AS SYMBOL,
        DATE::DATE AS DATE,
        CLOSE::FLOAT AS CLOSE,
        NULLIF(TRIM(SOURCE), '') AS SOURCE,
        INGESTED_AT::TIMESTAMP_NTZ AS INGESTED_AT,
        OPEN,
        HIGH,
        LOW,
        ADJ_CLOSE,
        VOLUME
    FROM {{ ref('bronze_aapl_daily') }}

)

SELECT
    SYMBOL,
    DATE,
    CLOSE,
    SOURCE,
    INGESTED_AT,
    OPEN,
    HIGH,
    LOW,
    ADJ_CLOSE,
    VOLUME
FROM standardized
WHERE SYMBOL IS NOT NULL
    AND DATE IS NOT NULL
    AND SOURCE IS NOT NULL
    AND INGESTED_AT IS NOT NULL