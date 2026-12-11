SELECT toString(id) AS id, event_id, event_type, user_id, resource_id,
       resource_type, metadata, occurred_at
FROM app_analytics.analytics_events
PREWHERE event_type IN ('storage.allocated', 'storage.released', 'file.uploaded', 'document.created')
     AND ({all_users:UInt8} = 1 OR user_id = {user_id:String})
ORDER BY analytics_events.id
