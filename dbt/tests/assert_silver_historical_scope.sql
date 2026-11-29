-- Verifica que no existan observaciones anteriores
-- al inicio histórico definido para el proyecto.

SELECT
    SYMBOL,
    DATE,
    'OUTSIDE_HISTORICAL_SCOPE' AS QUALITY_ISSUE
FROM {{ ref('silver_aapl_daily') }}
WHERE DATE < TO_DATE('2010-07-01')