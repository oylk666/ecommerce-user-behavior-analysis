-- Sessions and orders per user, the input for confidence intervals.
SELECT user_id, COUNT(*) AS sessions, SUM(purchases > 0) AS orders
FROM sessions
GROUP BY user_id;
