WITH expected_sessions AS (

    SELECT TRADE_DATE
    FROM {{ ref('nasdaq_trading_calendar') }}
    WHERE TRADE_DATE >= TO_DATE('{{ var("start_date", "2010-07-01") }}')
        AND TRADE_DATE < TO_DATE('{{ var("end_date", "2026-10-01") }}')

),

observed_sessions AS (

    SELECT DISTINCT DATE AS TRADE_DATE
    FROM {{ ref('silver_aapl_daily') }}
    WHERE SYMBOL = 'AAPL'
        AND DATE >= TO_DATE('{{ var("start_date", "2010-07-01") }}')
        AND DATE < TO_DATE('{{ var("end_date", "2026-10-01") }}')

)

SELECT
    COALESCE(e.TRADE_DATE, o.TRADE_DATE) AS TRADE_DATE,
    CASE
        WHEN o.TRADE_DATE IS NULL THEN 'MISSING_SESSION'
        WHEN e.TRADE_DATE IS NULL THEN 'UNEXPECTED_SESSION'
    END AS QUALITY_ISSUE
FROM expected_sessions e
FULL OUTER JOIN observed_sessions o
    ON e.TRADE_DATE = o.TRADE_DATE
WHERE e.TRADE_DATE IS NULL
    OR o.TRADE_DATE IS NULL