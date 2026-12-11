SELECT totals.user_id, totals.event_count,
       (
           SELECT max(toInt64(e.occurred_at))
           FROM app_analytics.analytics_events AS e
           WHERE e.user_id = totals.user_id
             AND fromUnixTimestamp64Nano(toInt64(e.occurred_at)) > parseDateTime64BestEffort({cutoff:String}, 9, 'UTC')
       ) AS last_activity
FROM (
    SELECT user_id, count(*) AS event_count
    FROM app_analytics.analytics_events
    WHERE fromUnixTimestamp64Nano(toInt64(occurred_at)) > parseDateTime64BestEffort({cutoff:String}, 9, 'UTC')
    GROUP BY user_id
) AS totals
ORDER BY event_count DESC, user_id
