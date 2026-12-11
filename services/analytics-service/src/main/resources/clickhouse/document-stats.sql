SELECT toString(e.id) AS id, e.event_id, e.event_type, e.user_id, e.resource_id,
       e.resource_type, e.metadata, e.occurred_at, d.content_type
FROM (
    SELECT id, event_id, event_type, user_id, resource_id, resource_type, metadata, occurred_at
    FROM app_analytics.analytics_events
    PREWHERE resource_id = {document_id:String}
) AS e
LEFT ANY JOIN app_analytics.documents AS d ON e.resource_id = d.id
ORDER BY e.id
