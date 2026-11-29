SELECT *
FROM {{ ref('silver_aapl_daily') }}
WHERE OPEN <= 0
    OR HIGH <= 0
    OR LOW <= 0
    OR CLOSE <= 0
    OR ADJ_CLOSE <= 0