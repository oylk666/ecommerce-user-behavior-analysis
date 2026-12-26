-- Traffic, purchases and revenue per category.
SELECT category_id,
       SUM(behavior_type = 'view')      AS views,
       SUM(behavior_type = 'purchase')  AS purchases,
       COUNT(DISTINCT item_id)          AS items,
       SUM(CASE WHEN behavior_type = 'purchase' THEN price END) AS revenue
FROM events
GROUP BY category_id;
