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
2. Check whether the chaos flag `chaos:notification-service:consumer_strict_schema` is set in Redis:
   ```
   redis-cli EXISTS chaos:notification-service:consumer_strict_schema
   ```
3. The SNS topic and the notifications DynamoDB table are encrypted with the app KMS key `alias/otterworks-app-<env>` (the SQS queues use SQS-managed SSE). `KMS` errors in the consumer or publisher logs, or messages piling up in the queue with no consumer errors, point at the key rather than the schema:
   ```
   kubectl logs -l app=notification-service --tail=200 -n otterworks | grep -i "KMS"
   aws kms describe-key --key-id alias/otterworks-app-dev --query 'KeyMetadata.[KeyState,Enabled]'
   ```

<!-- TODO: Complete investigation steps -->

## Resolution Steps

<!-- TODO -->

## Post-Incident

<!-- TODO -->
