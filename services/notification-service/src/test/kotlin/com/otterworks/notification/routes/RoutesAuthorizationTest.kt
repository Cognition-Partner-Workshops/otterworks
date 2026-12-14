package com.otterworks.notification.routes

import com.otterworks.notification.configurePlugins
import com.otterworks.notification.model.DeliveryChannel
import com.otterworks.notification.model.Notification
import com.otterworks.notification.model.NotificationPreference
import com.otterworks.notification.repository.NotificationRepository
import com.otterworks.notification.service.NotificationService
import com.otterworks.notification.websocket.WebSocketManager
import io.ktor.client.request.delete
import io.ktor.client.request.get
import io.ktor.client.request.header
import io.ktor.client.request.put
import io.ktor.client.request.setBody
import io.ktor.client.statement.bodyAsText
import io.ktor.http.ContentType
import io.ktor.http.HttpStatusCode
import io.ktor.http.contentType
import io.ktor.server.application.install
import io.ktor.server.testing.ApplicationTestBuilder
import io.ktor.server.testing.testApplication
import io.micrometer.prometheus.PrometheusConfig
import io.micrometer.prometheus.PrometheusMeterRegistry
import io.mockk.coEvery
import io.mockk.coVerify
import io.mockk.mockk
import org.koin.core.context.stopKoin
import org.koin.dsl.module
import org.koin.ktor.plugin.Koin
import kotlin.test.AfterTest
import kotlin.test.BeforeTest
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertTrue

class RoutesAuthorizationTest {

    private val alice = "alice-id"
    private val mallory = "mallory-id"

    private val alicesNotification = Notification(
        id = "n-alice",
        userId = alice,
        type = "file_shared",
        title = "File Shared With You",
        message = "secret message for alice",
        createdAt = "2024-01-01T00:00:00Z",
    )

    private val repository = mockk<NotificationRepository>(relaxed = true).also {
        coEvery { it.getNotificationById("n-alice") } returns alicesNotification
        coEvery { it.getNotificationById("n-missing") } returns null
        coEvery { it.markAsRead(any()) } returns true
        coEvery { it.deleteNotification(any()) } returns true
        coEvery { it.getNotificationsByUserId(any(), any(), any()) } returns Pair(emptyList(), 0)
        coEvery { it.getNotificationsByUserId(alice, any(), any()) } returns Pair(listOf(alicesNotification), 1)
        coEvery { it.getUnreadCount(any()) } returns 0
        coEvery { it.getUnreadCount(alice) } returns 1
        coEvery { it.markAllAsRead(any()) } returns 0
        coEvery { it.getPreferences(any()) } answers { NotificationPreference(userId = firstArg()) }
    }

    @BeforeTest
    @AfterTest
    fun resetKoin() = stopKoin()

    private fun routesTest(block: suspend ApplicationTestBuilder.() -> Unit) = testApplication {
        application {
            configurePlugins()
            install(Koin) {
                modules(
                    module {
                        single { mockk<WebSocketManager>(relaxed = true) }
                        single {
                            NotificationService(
                                repository = repository,
                                emailSender = mockk(relaxed = true),
                                webSocketManager = get(),
                                meterRegistry = null,
                            )
                        }
                    },
                )
            }
            configureRouting(PrometheusMeterRegistry(PrometheusConfig.DEFAULT))
        }
        block()
    }

    @Test
    fun `GET by id returns 404 for another user's notification`() = routesTest {
        val response = client.get("/api/v1/notifications/n-alice") { header("X-User-ID", mallory) }
        assertEquals(HttpStatusCode.NotFound, response.status)
        assertFalse(response.bodyAsText().contains("secret message"))
    }

    @Test
    fun `GET by id returns the owner's notification`() = routesTest {
        val response = client.get("/api/v1/notifications/n-alice") { header("X-User-ID", alice) }
        assertEquals(HttpStatusCode.OK, response.status)
        assertTrue(response.bodyAsText().contains("secret message"))
    }

    @Test
    fun `PUT read returns 404 and does not mark another user's notification`() = routesTest {
        val response = client.put("/api/v1/notifications/n-alice/read") { header("X-User-ID", mallory) }
        assertEquals(HttpStatusCode.NotFound, response.status)
        coVerify(exactly = 0) { repository.markAsRead(any()) }
    }

    @Test
    fun `PUT read marks the owner's notification`() = routesTest {
        val response = client.put("/api/v1/notifications/n-alice/read") { header("X-User-ID", alice) }
        assertEquals(HttpStatusCode.NoContent, response.status)
        coVerify(exactly = 1) { repository.markAsRead("n-alice") }
    }

    @Test
    fun `DELETE returns 404 and does not delete another user's notification`() = routesTest {
        val response = client.delete("/api/v1/notifications/n-alice") { header("X-User-ID", mallory) }
        assertEquals(HttpStatusCode.NotFound, response.status)
        coVerify(exactly = 0) { repository.deleteNotification(any()) }
    }

    @Test
    fun `DELETE removes the owner's notification`() = routesTest {
        val response = client.delete("/api/v1/notifications/n-alice") { header("X-User-ID", alice) }
        assertEquals(HttpStatusCode.NoContent, response.status)
        coVerify(exactly = 1) { repository.deleteNotification("n-alice") }
    }

    @Test
    fun `PUT preferences rejects a body userId that differs from the caller`() = routesTest {
        val response = client.put("/api/v1/preferences") {
            header("X-User-ID", mallory)
            contentType(ContentType.Application.Json)
            setBody("""{"userId":"$alice","eventType":"file_shared","channels":[]}""")
        }
        assertEquals(HttpStatusCode.Forbidden, response.status)
        coVerify(exactly = 0) { repository.savePreferences(any()) }
    }

    @Test
    fun `PUT preferences without body userId updates the caller's preferences`() = routesTest {
        val response = client.put("/api/v1/preferences") {
            header("X-User-ID", mallory)
            contentType(ContentType.Application.Json)
            setBody("""{"eventType":"file_shared","channels":["IN_APP"]}""")
        }
        assertEquals(HttpStatusCode.NoContent, response.status)
        coVerify(exactly = 1) {
            repository.savePreferences(
                match { it.userId == mallory && it.channels["file_shared"] == listOf(DeliveryChannel.IN_APP) },
            )
        }
    }

    @Test
    fun `PUT preferences accepts a body userId equal to the caller`() = routesTest {
        val response = client.put("/api/v1/preferences") {
            header("X-User-ID", alice)
            contentType(ContentType.Application.Json)
            setBody("""{"userId":"$alice","eventType":"file_shared","channels":["EMAIL"]}""")
        }
        assertEquals(HttpStatusCode.NoContent, response.status)
        coVerify(exactly = 1) { repository.savePreferences(match { it.userId == alice }) }
    }

    @Test
    fun `list routes ignore the user_id query parameter`() = routesTest {
        val list = client.get("/api/v1/notifications?user_id=$alice") { header("X-User-ID", mallory) }
        assertEquals(HttpStatusCode.OK, list.status)
        assertFalse(list.bodyAsText().contains("n-alice"))

        val unread = client.get("/api/v1/notifications/unread-count?user_id=$alice") { header("X-User-ID", mallory) }
        assertTrue(unread.bodyAsText().contains(mallory))
        assertFalse(unread.bodyAsText().contains(alice))

        client.put("/api/v1/notifications/read-all?user_id=$alice") { header("X-User-ID", mallory) }
        coVerify(exactly = 0) { repository.markAllAsRead(alice) }

        val preferences = client.get("/api/v1/preferences?user_id=$alice") { header("X-User-ID", mallory) }
        assertTrue(preferences.bodyAsText().contains(mallory))
        assertFalse(preferences.bodyAsText().contains(alice))
    }

    @Test
    fun `every route requires the X-User-ID header`() = routesTest {
        val json = """{"userId":"$alice","eventType":"file_shared","channels":[]}"""
        val responses = listOf(
            client.get("/api/v1/notifications?user_id=$alice"),
            client.get("/api/v1/notifications/unread-count?user_id=$alice"),
            client.get("/api/v1/notifications/n-alice"),
            client.put("/api/v1/notifications/n-alice/read"),
            client.put("/api/v1/notifications/read-all?user_id=$alice"),
            client.delete("/api/v1/notifications/n-alice"),
            client.get("/api/v1/preferences?user_id=$alice"),
            client.put("/api/v1/preferences") {
                contentType(ContentType.Application.Json)
                setBody(json)
            },
        )
        responses.forEach { assertEquals(HttpStatusCode.Unauthorized, it.status) }
        coVerify(exactly = 0) { repository.savePreferences(any()) }
        coVerify(exactly = 0) { repository.markAsRead(any()) }
        coVerify(exactly = 0) { repository.deleteNotification(any()) }
    }
}
