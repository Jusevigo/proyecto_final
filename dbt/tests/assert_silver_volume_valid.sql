SELECT *
FROM {{ ref('silver_aapl_daily') }}
WHERE VOLUME <= 0