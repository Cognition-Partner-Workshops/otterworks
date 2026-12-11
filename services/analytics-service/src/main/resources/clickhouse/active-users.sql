SELECT user_id, count() AS event_count,
       max(toUnixTimestamp64Nano(event_time)) AS last_activity
FROM app_analytics.analytics_events
WHERE event_time > parseDateTime64BestEffort({cutoff:String}, 9, 'UTC')
GROUP BY user_id
ORDER BY event_count DESC, user_id
