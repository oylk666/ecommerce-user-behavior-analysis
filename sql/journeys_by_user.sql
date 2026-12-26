-- Journeys and purchases per user (and category), the input for confidence intervals.
SELECT user_id, category_id,
       COUNT(*)    AS viewed,
       SUM(intent) AS intent,
       SUM(bought) AS bought
FROM journeys
WHERE view_ts <= :last_view_ts
GROUP BY user_id, category_id;
