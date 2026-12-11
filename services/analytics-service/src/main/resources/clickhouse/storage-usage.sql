SELECT *
FROM app_analytics.analytics_events
WHERE ({all_users:UInt8} = 1 OR user_id = {user_id:String})
  AND event_type IN ('storage.allocated', 'storage.released', 'file.uploaded', 'document.created')
ORDER BY toInt64(id)
