SELECT event_id, event_type, user_id, resource_id, resource_type, occurred_at
FROM app_analytics.analytics_events
WHERE event_time > parseDateTime64BestEffort({cutoff:String}, 9, 'UTC')
ORDER BY event_time DESC, id
