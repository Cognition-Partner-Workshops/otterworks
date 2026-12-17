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
}
