-- Purchases per item, including items that were seen but never bought.
SELECT item_id,
       MIN(category_id)                AS category_id,
       SUM(behavior_type = 'view')     AS views,
       SUM(behavior_type = 'purchase') AS purchases
FROM events
GROUP BY item_id
ORDER BY purchases DESC, views DESC, item_id;
