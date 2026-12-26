-- What did users do with an item before they first bought it?
-- Purchases in the first :window_seconds are left out: what came before them may be missing.
WITH first_purchase AS (
    SELECT user_id, item_id, MIN(event_id) AS purchase_id, MIN(ts) AS purchase_ts
    FROM events
    WHERE behavior_type = 'purchase'
    GROUP BY user_id, item_id
),
before AS (
    SELECT p.purchase_id,
           COALESCE(MAX(e.behavior_type = 'view'), 0)     AS viewed,
           COALESCE(MAX(e.behavior_type = 'cart'), 0)     AS carted,
           COALESCE(MAX(e.behavior_type = 'favorite'), 0) AS favorited
    FROM first_purchase p
    LEFT JOIN events e
      ON e.user_id = p.user_id
     AND e.item_id = p.item_id
     AND e.event_id < p.purchase_id
     AND e.ts >= p.purchase_ts - :window_seconds
    WHERE p.purchase_ts >= :first_ts + :window_seconds
    GROUP BY p.purchase_id
)
SELECT CASE
           WHEN carted AND favorited THEN 'cart_and_favorite'
           WHEN carted               THEN 'cart'
           WHEN favorited            THEN 'favorite'
           WHEN viewed               THEN 'view_only'
           ELSE 'nothing'
       END      AS path,
       COUNT(*) AS purchases
FROM before
GROUP BY path
ORDER BY purchases DESC;
