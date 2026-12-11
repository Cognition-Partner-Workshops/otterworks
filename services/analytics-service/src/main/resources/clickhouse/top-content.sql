SELECT e.*, d.content_type
FROM app_analytics.analytics_events AS e
LEFT JOIN app_analytics.documents AS d ON e.resource_id = d.id
WHERE fromUnixTimestamp64Nano(toInt64(e.occurred_at)) > parseDateTime64BestEffort({cutoff:String}, 9, 'UTC')
  AND e.resource_type IN ('document', 'file')
ORDER BY toInt64(e.id)
