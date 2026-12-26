-- Sessions and orders by weekday and hour of the session's first event.
SELECT CAST(strftime('%w', start_ts, 'unixepoch') + 6 AS INTEGER) % 7 AS weekday,  -- 0 = Monday
       CAST(strftime('%H', start_ts, 'unixepoch') AS INTEGER)         AS hour,
       COUNT(*)            AS sessions,
       SUM(purchases > 0)  AS orders
FROM sessions
GROUP BY weekday, hour;
