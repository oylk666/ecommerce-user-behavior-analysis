-- Headline numbers for the days :from_day to :to_day (both included).
WITH event_part AS (
    SELECT COUNT(*)                          AS events,
           COUNT(DISTINCT user_id)           AS users,
           SUM(behavior_type = 'view')       AS views,
           SUM(behavior_type = 'purchase')   AS purchases
    FROM events
    WHERE day_idx BETWEEN :from_day AND :to_day
),
session_part AS (
    SELECT COUNT(*)            AS sessions,
           SUM(purchases > 0)  AS orders,
           SUM(events = 1)     AS bounces,
           SUM(revenue)        AS revenue
    FROM sessions
    WHERE day_idx BETWEEN :from_day AND :to_day
),
buyer_part AS (
    SELECT COUNT(*) AS buyers, SUM(orders >= 2) AS repeat_buyers
    FROM (
        SELECT user_id, COUNT(*) AS orders
        FROM sessions
        WHERE purchases > 0 AND day_idx BETWEEN :from_day AND :to_day
        GROUP BY user_id
    )
)
SELECT * FROM event_part, session_part, buyer_part;
