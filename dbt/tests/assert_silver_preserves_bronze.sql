WITH bronze_count AS (

    SELECT COUNT(*) AS TOTAL_BRONZE
    FROM {{ ref('bronze_aapl_daily') }}

),

silver_count AS (

    SELECT COUNT(*) AS TOTAL_SILVER
    FROM {{ ref('silver_aapl_daily') }}

)

SELECT
    TOTAL_BRONZE,
    TOTAL_SILVER,
    TOTAL_BRONZE - TOTAL_SILVER AS DISCARDED_RECORDS
FROM bronze_count
CROSS JOIN silver_count
WHERE TOTAL_BRONZE != TOTAL_SILVER