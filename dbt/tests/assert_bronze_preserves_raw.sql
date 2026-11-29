WITH raw_count AS (

    SELECT COUNT(*) AS TOTAL_RAW
    FROM {{ source('raw', 'aapl_daily') }}

),

bronze_count AS (

    SELECT COUNT(*) AS TOTAL_BRONZE
    FROM {{ ref('bronze_aapl_daily') }}

)

SELECT
    TOTAL_RAW,
    TOTAL_BRONZE,
    TOTAL_RAW - TOTAL_BRONZE AS DIFFERENCE
FROM raw_count
CROSS JOIN bronze_count
WHERE TOTAL_RAW != TOTAL_BRONZE