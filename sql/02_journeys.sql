-- Journeys: one row per user and item, starting at the first view.
-- Everything counts only if it happens after that view and within :window_seconds,
-- so a purchase can never be credited to a view that came later or to another item.
CREATE INDEX idx_events_journey ON events (user_id, item_id, behavior_type, event_id, ts);

CREATE TABLE journeys AS
WITH first_view AS (
    SELECT user_id, item_id,
           MIN(event_id)    AS view_id,
           MIN(ts)          AS view_ts,
           MIN(category_id) AS category_id
    FROM events
    WHERE behavior_type = 'view'
    GROUP BY user_id, item_id
),
bought AS (
    SELECT v.view_id,
           MIN(e.event_id) AS purchase_id,
           MIN(e.ts)       AS purchase_ts
    FROM first_view v
    JOIN events e
      ON e.user_id = v.user_id
     AND e.item_id = v.item_id
     AND e.behavior_type = 'purchase'
     AND e.event_id > v.view_id
     AND e.ts <= v.view_ts + :window_seconds
    GROUP BY v.view_id
),
intent AS (
    -- A cart or favorite event after the view and, if there is a purchase, before it.
    SELECT v.view_id
    FROM first_view v
    LEFT JOIN bought b USING (view_id)
    JOIN events e
      ON e.user_id = v.user_id
     AND e.item_id = v.item_id
     AND e.behavior_type IN ('cart', 'favorite')
     AND e.event_id > v.view_id
     AND e.ts <= v.view_ts + :window_seconds
     AND (b.purchase_id IS NULL OR e.event_id < b.purchase_id)
    GROUP BY v.view_id
)
SELECT v.user_id,
       v.item_id,
       v.category_id,
       v.view_ts,
       v.view_id IN (SELECT view_id FROM intent) AS intent,
       b.purchase_ts IS NOT NULL                 AS bought,
       b.purchase_ts - v.view_ts                 AS seconds_to_purchase
FROM first_view v
LEFT JOIN bought b USING (view_id);
