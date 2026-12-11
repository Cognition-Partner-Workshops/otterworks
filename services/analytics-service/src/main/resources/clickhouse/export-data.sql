SELECT event_id, event_type, user_id, resource_id, resource_type, occurred_at
FROM app_analytics.analytics_events
WHERE fromUnixTimestamp64Nano(toInt64(occurred_at)) > parseDateTime64BestEffort({cutoff:String}, 9, 'UTC')
ORDER BY toInt64(occurred_at) DESC, toInt64(id)
