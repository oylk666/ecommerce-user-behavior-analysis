-- One row per day with activity.
WITH e AS (
    SELECT day_idx,
           COUNT(DISTINCT user_id)          AS users,
           SUM(behavior_type = 'view')      AS views,
           SUM(behavior_type = 'purchase')  AS purchases
    FROM events
    GROUP BY day_idx
),
s AS (
    SELECT day_idx,
           COUNT(*)            AS sessions,
           SUM(purchases > 0)  AS orders,
           COALESCE(SUM(revenue), 0) AS revenue
    FROM sessions
    GROUP BY day_idx
)
SELECT e.day_idx, e.users, e.views, e.purchases,
       COALESCE(s.sessions, 0) AS sessions,
       COALESCE(s.orders, 0)   AS orders,
       COALESCE(s.revenue, 0)  AS revenue
FROM e LEFT JOIN s USING (day_idx)
ORDER BY e.day_idx;
