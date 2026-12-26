-- One row per user as of the end of :as_of_day: recency, frequency, monetary value and interest.
WITH activity AS (
    SELECT user_id,
           MAX(day_idx)                                                          AS last_day,
           MAX(CASE WHEN behavior_type IN ('cart', 'favorite') THEN day_idx END) AS last_intent_day
    FROM events
    WHERE day_idx <= :as_of_day
    GROUP BY user_id
),
buying AS (
    SELECT user_id, MAX(day_idx) AS last_order_day, COUNT(*) AS orders, SUM(revenue) AS revenue
    FROM sessions
    WHERE purchases > 0 AND day_idx <= :as_of_day
    GROUP BY user_id
)
SELECT a.user_id,
       :as_of_day - a.last_day        AS days_since_active,
       :as_of_day - a.last_intent_day AS days_since_intent,
       :as_of_day - b.last_order_day  AS recency,
       COALESCE(b.orders, 0)          AS frequency,
       b.revenue                      AS monetary
FROM activity a
LEFT JOIN buying b USING (user_id)
ORDER BY a.user_id;
