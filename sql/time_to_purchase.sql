-- Time from the first view of an item to its purchase, for journeys that ended in one.
SELECT CASE
           WHEN seconds_to_purchase <= 600    THEN 0  -- within 10 minutes
           WHEN seconds_to_purchase <= 3600   THEN 1  -- within an hour
           WHEN seconds_to_purchase <= 86400  THEN 2  -- within a day
           WHEN seconds_to_purchase <= 259200 THEN 3  -- within three days
           ELSE 4                                     -- later, up to the window
       END      AS bucket,
       COUNT(*) AS purchases
FROM journeys
WHERE bought AND view_ts <= :last_view_ts
GROUP BY bucket
ORDER BY bucket;
