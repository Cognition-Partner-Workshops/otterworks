# Runbook: Notification Processing Failures

**Severity:** Critical

## Alert

`NotificationConsumerProcessingErrors` -- fires when the notification-service SQS consumer is generating sustained processing errors.

## Symptoms

- Users stop receiving notifications (email, in-app) for shared files and document updates.
- The Chaos Scenarios dashboard shows non-zero processing error rate on the notification-service panel.
- SQS queue depth grows unboundedly as failed messages re-enter after visibility timeout.

## Investigation Steps

1. Check notification-service consumer logs for deserialization errors:
   ```
   kubectl logs -l app=notification-service --tail=100 -n otterworks | grep -i "deseriali\|timestamp\|schema"
   ```
2. Check the error and discard rates and the queue depth:
   ```
   sum(rate(notifications_processing_errors_total{job="notification-service"}[2m]))
   sum(rate(notifications_processing_discarded_total{job="notification-service"}[2m]))
   aws sqs get-queue-attributes --queue-url "$SQS_QUEUE_URL" \
     --attribute-names ApproximateNumberOfMessages ApproximateNumberOfMessagesNotVisible
   ```
3. Inspect a failing message body. `timestamp` may be an RFC 3339 string or a Unix epoch
   number (seconds or milliseconds); both are accepted. Any other parse failure is a
   producer contract change.

## Resolution Steps

1. Deploy a notification-service build that includes `FlexibleTimestampSerializer`; backlog
   messages with epoch timestamps are then processed and deleted on their next delivery.
2. Messages that still cannot be parsed are left for the queue's redrive policy for
   `SQS_MAX_RECEIVE_COUNT` receives (default 3) and deleted after that, so the queue cannot
   grow without bound. Fix the producer and replay from the DLQ if one is configured.

## Post-Incident

- Confirm the error rate is back to zero and queue depth is draining.
- Add the offending payload as a case in `SqsConsumerTest`.
