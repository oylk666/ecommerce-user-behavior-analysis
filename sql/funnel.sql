-- Ordered funnel per user and item: view -> cart or favorite -> purchase.
-- Only first views old enough to have had the full window are counted (:last_view_ts).
SELECT COUNT(*)                                AS viewed,
       COALESCE(SUM(intent), 0)                AS intent,
       COALESCE(SUM(intent AND bought), 0)     AS bought_after_intent,
       COALESCE(SUM(NOT intent AND bought), 0) AS bought_directly
FROM journeys
WHERE view_ts <= :last_view_ts;
