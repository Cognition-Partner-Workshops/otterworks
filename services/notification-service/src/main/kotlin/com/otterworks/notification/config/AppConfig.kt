package com.otterworks.notification.config

data class AppConfig(
    val port: Int,
    val awsRegion: String,
    val awsEndpointUrl: String?,
    val sqsQueueUrl: String?,
    val redisHost: String,
    val redisPort: Int,
    val snsTopicArn: String,
    val dynamoDbTableNotifications: String,
    val dynamoDbTablePreferences: String,
    val sesFromEmail: String,
    val sqsPollIntervalMs: Long,
    val sqsMaxMessages: Int,
    val sqsWaitTimeSeconds: Int,
) {
    companion object {
        fun load(env: Map<String, String> = System.getenv()): AppConfig {
            fun required(key: String): String =
                requireNotNull(env[key]?.trim()?.takeIf { it.isNotEmpty() }) { "$key must be set" }

            // Older tenant charts explicitly supplied two empty eventing values when eventing was off.
            val legacyTenantWithoutEventing = env["SQS_ENABLED"] == null &&
                !env["KUBERNETES_SERVICE_HOST"].isNullOrBlank() && env["REDIS_HOST"] == "redis" &&
                env["SNS_TOPIC_ARN"] == "" && env["SQS_QUEUE_URL"] == ""
            val sqsEnabled = !env["SQS_ENABLED"].equals("false", ignoreCase = true) && !legacyTenantWithoutEventing

            return AppConfig(
                port = env["PORT"]?.toIntOrNull() ?: 8086,
                awsRegion = env["AWS_REGION"] ?: "us-east-1",
                awsEndpointUrl = env["AWS_ENDPOINT_URL"],
                sqsQueueUrl = if (sqsEnabled) required("SQS_QUEUE_URL") else null,
                redisHost = required("REDIS_HOST"),
                redisPort = env["REDIS_PORT"]?.toIntOrNull() ?: 6379,
                snsTopicArn = env["SNS_TOPIC_ARN"]
                    ?: "arn:aws:sns:us-east-1:000000000000:otterworks-events",
                dynamoDbTableNotifications = env["DYNAMODB_TABLE_NOTIFICATIONS"]
                    ?: "otterworks-notifications",
                dynamoDbTablePreferences = env["DYNAMODB_TABLE_PREFERENCES"]
                    ?: "otterworks-notification-preferences",
                sesFromEmail = env["SES_FROM_EMAIL"]
                    ?: "notifications@otterworks.io",
                sqsPollIntervalMs = env["SQS_POLL_INTERVAL_MS"]?.toLongOrNull() ?: 5000L,
                sqsMaxMessages = env["SQS_MAX_MESSAGES"]?.toIntOrNull() ?: 10,
                sqsWaitTimeSeconds = env["SQS_WAIT_TIME_SECONDS"]?.toIntOrNull() ?: 20,
            )
        }
    }
}
