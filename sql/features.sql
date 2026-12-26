-- What was known about each recently active user at the start of day :cutoff_day.
-- Every column uses only events before that day; "bought" is the outcome in the
-- :horizon_days that follow. Keeping the two apart is what prevents leakage.
WITH recent AS (
    SELECT *
    FROM events
    WHERE day_idx >= :cutoff_day - :lookback_days AND day_idx < :cutoff_day
),
activity AS (
    SELECT user_id,
           :cutoff_day - MAX(day_idx)                AS days_since_active,
           COUNT(DISTINCT day_idx)                   AS active_days,
           COUNT(DISTINCT category_id)               AS categories,
           SUM(behavior_type = 'view')               AS views,
           SUM(behavior_type IN ('cart', 'favorite')) AS intents,
           SUM(behavior_type = 'purchase')           AS purchases,
           SUM(behavior_type = 'view' AND day_idx >= :cutoff_day - :short_days) AS views_recent,
           SUM(behavior_type IN ('cart', 'favorite') AND day_idx >= :cutoff_day - :short_days) AS intents_recent
    FROM recent
    GROUP BY user_id
),
item_state AS (
    SELECT user_id, item_id,
           MAX(CASE WHEN behavior_type IN ('cart', 'favorite') THEN event_id END) AS last_intent,
           MAX(CASE WHEN behavior_type = 'purchase' THEN event_id END)            AS last_purchase
    FROM recent
    WHERE day_idx >= :cutoff_day - :short_days
    GROUP BY user_id, item_id
),
waiting AS (
    -- Items in cart or favorites that have not been bought since.
    SELECT user_id, COUNT(*) AS open_items
    FROM item_state
    WHERE last_intent IS NOT NULL AND (last_purchase IS NULL OR last_purchase < last_intent)
    GROUP BY user_id
),
history AS (
    SELECT user_id, :cutoff_day - MIN(day_idx) AS days_known
    FROM events
    WHERE day_idx < :cutoff_day
    GROUP BY user_id
),
outcome AS (
    SELECT DISTINCT user_id
    FROM events
    WHERE behavior_type = 'purchase'
      AND day_idx >= :cutoff_day AND day_idx < :cutoff_day + :horizon_days
)
SELECT a.*,
       COALESCE(w.open_items, 0) AS open_items,
       h.days_known,
       o.user_id IS NOT NULL     AS bought
FROM activity a
JOIN history h USING (user_id)
LEFT JOIN waiting w USING (user_id)
LEFT JOIN outcome o ON o.user_id = a.user_id
ORDER BY a.user_id;
