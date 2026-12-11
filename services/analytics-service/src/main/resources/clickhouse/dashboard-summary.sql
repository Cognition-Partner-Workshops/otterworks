WITH event_time > parseDateTime64BestEffort({cutoff:String}, 9, 'UTC') AS in_window
SELECT uniqExactIf(user_id, in_window) AS active_users,
       countIf(in_window AND event_type = 'document.created') AS documents_created,
       countIf(in_window AND event_type = 'file.uploaded') AS files_uploaded,
       greatest(0, sum(multiIf(event_type = 'storage.allocated', storage_bytes, event_type = 'storage.released', -storage_bytes, 0))) AS storage_used,
       countIf(in_window AND event_type = 'collab.session_started') AS collab_sessions,
       countIf(in_window) AS total_events
FROM app_analytics.analytics_events FINAL
