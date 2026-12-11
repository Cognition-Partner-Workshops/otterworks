SELECT e.*, d.content_type
FROM app_analytics.analytics_events AS e
LEFT JOIN app_analytics.documents AS d ON e.resource_id = d.id
WHERE e.resource_id = {document_id:String}
ORDER BY toInt64(e.id)
