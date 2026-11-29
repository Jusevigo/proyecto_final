WITH requested_period AS (

    SELECT
        TO_DATE('{{ var("start_date", "2010-07-01") }}') AS START_DATE,
        TO_DATE('{{ var("end_date", "2026-10-01") }}') AS END_DATE

),

calendar_coverage AS (

    SELECT
        TO_DATE('2010-07-01') AS MIN_COVERAGE_DATE,
        TO_DATE('2028-01-01') AS MAX_COVERAGE_DATE,
        COUNT(*) AS TOTAL_SESSIONS

    FROM {{ ref('nasdaq_trading_calendar') }}

)

SELECT
    START_DATE,
    END_DATE,
    MIN_COVERAGE_DATE,
    MAX_COVERAGE_DATE,
    TOTAL_SESSIONS,

    CASE
        WHEN START_DATE >= END_DATE
            THEN 'INVALID_DATE_RANGE'

        WHEN START_DATE < MIN_COVERAGE_DATE
            THEN 'START_DATE_OUT_OF_COVERAGE'

        WHEN END_DATE > MAX_COVERAGE_DATE
            THEN 'END_DATE_OUT_OF_COVERAGE'

        WHEN TOTAL_SESSIONS = 0
            THEN 'EMPTY_CALENDAR'

    END AS QUALITY_ISSUE

FROM requested_period
CROSS JOIN calendar_coverage

WHERE START_DATE >= END_DATE
    OR START_DATE < MIN_COVERAGE_DATE
    OR END_DATE > MAX_COVERAGE_DATE
    OR TOTAL_SESSIONS = 0