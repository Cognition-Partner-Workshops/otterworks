package com.otterworks.notification.config

import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertNull

class AppConfigTest {
    private val env = mapOf(
        "REDIS_HOST" to "redis",
        "SQS_QUEUE_URL" to "https://sqs.us-east-1.amazonaws.com/123456789012/notifications",
    )
    private val legacyTenantEnv = env + mapOf(
        "KUBERNETES_SERVICE_HOST" to "kubernetes",
        "SNS_TOPIC_ARN" to "",
        "SQS_QUEUE_URL" to "",
    )

    @Test
    fun `required config names each missing key`() {
        for (key in env.keys) {
            val error = assertFailsWith<IllegalArgumentException> { AppConfig.load(env - key) }
            assertEquals("$key must be set", error.message)
        }
    }

    @Test
    fun `required config names each blank key`() {
        for (key in env.keys) {
            for (blank in listOf("", " \t ")) {
                val error = assertFailsWith<IllegalArgumentException> { AppConfig.load(env + (key to blank)) }
                assertEquals("$key must be set", error.message)
            }
        }
    }

    @Test
    fun `loads configured endpoints`() {
        val config = AppConfig.load(env + ("REDIS_PORT" to "6380"))
        assertEquals(env["REDIS_HOST"], config.redisHost)
        assertEquals(6380, config.redisPort)
        assertEquals(env["SQS_QUEUE_URL"], config.sqsQueueUrl)
    }

    @Test
    fun `no queue is needed when polling is explicitly disabled`() {
        val config = AppConfig.load(env - "SQS_QUEUE_URL" + ("SQS_ENABLED" to "false"))
        assertNull(config.sqsQueueUrl)
    }

    @Test
    fun `legacy tenants explicitly wired without eventing do not poll`() {
        assertNull(AppConfig.load(legacyTenantEnv).sqsQueueUrl)
    }

    @Test
    fun `legacy compatibility does not excuse missing queues or override explicit enablement`() {
        for (invalidEnv in listOf(
            legacyTenantEnv - "SQS_QUEUE_URL",
            legacyTenantEnv - "SNS_TOPIC_ARN",
            legacyTenantEnv - "KUBERNETES_SERVICE_HOST",
            legacyTenantEnv + ("REDIS_HOST" to "redis.example.com"),
            legacyTenantEnv + ("SQS_ENABLED" to "true"),
        )) {
            val error = assertFailsWith<IllegalArgumentException> { AppConfig.load(invalidEnv) }
            assertEquals("SQS_QUEUE_URL must be set", error.message)
        }
    }
}
