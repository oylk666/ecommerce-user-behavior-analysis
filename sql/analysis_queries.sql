-- User behavior count by type
SELECT behavior_type, COUNT(*) AS count
FROM user_behavior
GROUP BY behavior_type
ORDER BY count DESC;

-- Daily purchase trend
SELECT DATE(timestamp) AS date, COUNT(*) AS purchase_count
FROM user_behavior
WHERE behavior_type = 'purchase'
GROUP BY DATE(timestamp)
ORDER BY date;

-- Hourly purchase trend
SELECT CAST(strftime('%H', timestamp) AS INTEGER) AS hour,
       COUNT(*) AS purchase_count
FROM user_behavior
WHERE behavior_type = 'purchase'
GROUP BY hour
ORDER BY hour;

-- Top 10 categories by purchase count
SELECT category_id, COUNT(*) AS purchase_count
FROM user_behavior
WHERE behavior_type = 'purchase'
GROUP BY category_id
ORDER BY purchase_count DESC
LIMIT 10;

-- Conversion funnel (unique users per stage)
SELECT 'view' AS stage, COUNT(DISTINCT user_id) AS users
FROM user_behavior WHERE behavior_type = 'view'
UNION ALL
SELECT 'cart', COUNT(DISTINCT user_id)
FROM user_behavior WHERE behavior_type = 'cart'
UNION ALL
SELECT 'favorite', COUNT(DISTINCT user_id)
FROM user_behavior WHERE behavior_type = 'favorite'
UNION ALL
SELECT 'purchase', COUNT(DISTINCT user_id)
FROM user_behavior WHERE behavior_type = 'purchase';

-- Overall view-to-purchase conversion rate
SELECT
    ROUND(
        100.0 * (
            SELECT COUNT(DISTINCT user_id) FROM user_behavior WHERE behavior_type = 'purchase'
        ) / (
            SELECT COUNT(DISTINCT user_id) FROM user_behavior WHERE behavior_type = 'view'
        ),
        2
    ) AS view_to_purchase_conversion_pct;
