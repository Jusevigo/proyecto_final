SELECT *
FROM {{ ref('silver_aapl_daily') }}
WHERE HIGH < LOW
    OR HIGH < OPEN
    OR HIGH < CLOSE
    OR LOW > OPEN
    OR LOW > CLOSE