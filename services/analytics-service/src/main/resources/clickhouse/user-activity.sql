SELECT *
FROM app_analytics.analytics_events
WHERE user_id = {user_id:String}
ORDER BY toInt64(id)
