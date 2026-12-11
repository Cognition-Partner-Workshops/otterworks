SELECT count(DISTINCT if(in_window, user_id, NULL)) AS active_users,
       countIf(in_window AND event_type = 'document.created') AS documents_created,
       countIf(in_window AND event_type = 'file.uploaded') AS files_uploaded,
       greatest(0, sum(multiIf(event_type = 'storage.allocated', bytes, event_type = 'storage.released', -bytes, 0))) AS storage_used,
       countIf(in_window AND event_type = 'collab.session_started') AS collab_sessions,
       countIf(in_window) AS total_events
FROM (
    SELECT e.*, u.created_at AS user_created_at,
           fromUnixTimestamp64Nano(toInt64(e.occurred_at)) > parseDateTime64BestEffort({cutoff:String}, 9, 'UTC') AS in_window,
           toInt64OrZero(JSONExtractString(ifNull(e.metadata, '{}'), 'bytes')) AS bytes
    FROM app_analytics.analytics_events AS e FINAL
    LEFT JOIN app_analytics.users AS u ON e.user_id = u.id
)
