SELECT toString(id) AS id, event_id, event_type, user_id, resource_id,
       resource_type, metadata, occurred_at
FROM app_analytics.analytics_events
PREWHERE user_id = {user_id:String}
ORDER BY analytics_events.id
