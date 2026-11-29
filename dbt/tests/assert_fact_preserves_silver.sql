WITH silver_count AS (

    SELECT COUNT(*) AS TOTAL_SILVER
    FROM {{ ref('silver_aapl_daily') }}

),

fact_count AS (

    SELECT COUNT(*) AS TOTAL_FACT
    FROM {{ ref('fact_aapl_daily') }}

)

SELECT
    TOTAL_SILVER,
    TOTAL_FACT,
    TOTAL_SILVER - TOTAL_FACT AS DIFFERENCE
FROM silver_count
CROSS JOIN fact_count
WHERE TOTAL_SILVER != TOTAL_FACT