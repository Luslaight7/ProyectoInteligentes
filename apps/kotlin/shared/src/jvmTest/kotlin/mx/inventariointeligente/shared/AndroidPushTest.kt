package mx.inventariointeligente.shared

import io.ktor.client.HttpClient
import io.ktor.client.engine.mock.MockEngine
import io.ktor.client.engine.mock.respond
import io.ktor.http.HttpHeaders
import io.ktor.http.HttpMethod
import io.ktor.http.HttpStatusCode
import io.ktor.http.content.TextContent
import kotlinx.coroutines.runBlocking
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertNotNull
import kotlin.test.assertNull

class AndroidPushTest {
    private val session = ActiveSession(UserProfile("admin", "administracion", Role.ADM), 1800, "session-token")

    @Test
    fun acceptsOnlyValidInboxLinks() {
        val id = "f4fe209b-d2cb-44d9-ae11-c1ec8788e166"
        val link = assertNotNull(PushNoticeLink.fromPayload("risk", id.uppercase()))
        assertEquals(InboxTarget(id, InboxKind.RISK), link.target)
        assertEquals("risk", link.kind)
        assertEquals(id, link.noticeId)
        assertNotNull(PushNoticeLink.fromPayload("report", id))
        assertEquals(InboxTarget(id, InboxKind.RISK_GROUP), PushNoticeLink.fromPayload("risk_group", id)?.target)
        assertNull(PushNoticeLink.fromPayload("external", id))
        assertNull(PushNoticeLink.fromPayload("risk", "../report/$id"))
        assertNull(PushNoticeLink.fromPayload("risk", null))
    }

    @Test
    fun registersCompatibilityTokenAndRevokesDeviceUsingCurrentSession() = runBlocking {
        val paths = mutableListOf<String>()
        val api = AuthApi("http://inventory.test", HttpClient(MockEngine { request ->
            paths.add(request.url.encodedPath)
            assertEquals("Bearer session-token", request.headers[HttpHeaders.Authorization])
            when (request.method) {
                HttpMethod.Put -> {
                    assertEquals("""{"registration_token":"firebase-test-token-with-privacy"}""",
                        (request.body as TextContent).text)
                    respond("""{"id":"device-1","registered_at":"2026-12-02T07:00:00Z"}""")
                }
                else -> {
                    assertEquals(HttpMethod.Delete, request.method)
                    respond("", HttpStatusCode.NoContent)
                }
            }
        }))
        try {
            val id = api.registerAndroidPush(session, "firebase-test-token-with-privacy")
            api.revokeAndroidPush(session, id)
            assertEquals(listOf("/notifications/devices", "/notifications/devices/device-1"), paths)
        } finally {
            api.close()
        }
    }

    @Test
    fun deviceConflictDoesNotRevealTheOtherAccountOrToken() = runBlocking {
        val api = AuthApi("http://inventory.test", HttpClient(MockEngine {
            respond("""{"detail":"dato interno"}""", HttpStatusCode.Conflict)
        }))
        try {
            val failure = assertFailsWith<AuthFailure> {
                api.registerAndroidPush(session, "firebase-test-token-with-privacy")
            }
            assertEquals("El dispositivo está vinculado a otra cuenta. Cierra la sesión de esa cuenta para cambiar el vínculo.",
                failure.message)
        } finally {
            api.close()
        }
    }
}
