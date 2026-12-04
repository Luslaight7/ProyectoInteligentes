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
import kotlin.test.assertNull
import kotlin.test.fail

class AuthApiTest {
    @Test
    fun serverAddressAcceptsHttpsAndOnlyTheExplicitDevelopmentHttpOrigin() {
        val development = "http://127.0.0.1:8000"
        assertEquals("https://192.168.1.20:8443", normalizeServerAddress(" https://192.168.1.20:8443/ "))
        assertEquals("https://inventario.example", normalizeServerAddress("HTTPS://Inventario.Example"))
        assertEquals(development, normalizeServerAddress(development, development))
        for (address in listOf(
            development, "http://192.168.1.20:8443", "https://192.168.1.300",
            "https://inventario.example:65536", "https://usuario@inventario.example",
            "https://inventario.example/ruta", "https://inventario.example?query",
        )) assertNull(normalizeServerAddress(address), address)
    }

    @Test
    fun connectionTestRequiresHealthyInventoryApiWithoutSendingCredentials() = runBlocking {
        for ((body, status) in listOf(
            """{"status":"ok","database":"ok"}""" to HttpStatusCode.OK,
            """{"status":"ok","database":"unavailable"}""" to HttpStatusCode.OK,
            """{"status":"unavailable","database":"unavailable"}""" to HttpStatusCode.ServiceUnavailable,
        )) {
            val api = AuthApi("https://inventory.test", HttpClient(MockEngine { request ->
                assertEquals(HttpMethod.Get, request.method)
                assertEquals("/health", request.url.encodedPath)
                assertNull(request.headers[HttpHeaders.Authorization])
                respond(body, status)
            }))
            try {
                if (status == HttpStatusCode.OK && body.contains("\"database\":\"ok\"")) {
                    api.checkHealth()
                } else {
                    assertFailsWith<AuthFailure> { api.checkHealth() }
                }
            } finally {
                api.close()
            }
        }
    }

    @Test
    fun loginReadsServerRoleAndLogoutRevokesTheSameSession() = runBlocking {
        val calls = mutableListOf<String>()
        val api = AuthApi("http://inventory.test", HttpClient(MockEngine { request ->
            calls.add(request.url.encodedPath)
            when (request.url.encodedPath) {
                "/auth/login" -> {
                    assertEquals(HttpMethod.Post, request.method)
                    assertEquals("""{"username":"operadora","password":"prueba-local"}""",
                        (request.body as TextContent).text)
                    respond("""{"access_token":"token-de-prueba","token_type":"bearer","expires_in":1800}""")
                }
                "/auth/me" -> {
                    assertEquals("Bearer token-de-prueba", request.headers[HttpHeaders.Authorization])
                    respond("""{"id":"dev-1","username":"operadora","role":"COM","is_active":true}""")
                }
                "/auth/logout" -> {
                    assertEquals("Bearer token-de-prueba", request.headers[HttpHeaders.Authorization])
                    respond("", HttpStatusCode.NoContent)
                }
                else -> fail("Ruta inesperada")
            }
        }))
        try {
            val active = api.login("operadora", "prueba-local")
            assertEquals(Role.COM, active.profile.role)
            assertEquals("operadora", active.profile.username)
            assertEquals(1800, active.expiresInSeconds)
            api.logout(active)
            assertEquals(listOf("/auth/login", "/auth/me", "/auth/logout"), calls)
        } finally {
            api.close()
        }
    }

    @Test
    fun displaysSafeMessageOnInvalidCredentialsOrUnavailableService() = runBlocking {
        for ((status, hint) in listOf(
            HttpStatusCode.Unauthorized to "El usuario o la contraseña",
            HttpStatusCode.UnprocessableEntity to "Revisa el formato",
            HttpStatusCode.ServiceUnavailable to "El servicio no está disponible",
        )) {
            val api = AuthApi("http://inventory.test", HttpClient(MockEngine {
                respond("""{"detail":"texto interno"}""", status)
            }))
            try {
                val failure = assertFailsWith<AuthFailure> { api.login("operadora", "incorrecta") }
                assertEquals(true, failure.message.orEmpty().startsWith(hint))
            } finally {
                api.close()
            }
        }
    }

    @Test
    fun invalidProfileCannotStartSession() = runBlocking {
        val api = AuthApi("http://inventory.test", HttpClient(MockEngine { request ->
            if (request.url.encodedPath == "/auth/login") {
                respond("""{"access_token":"token-de-prueba","expires_in":1800}""")
            } else {
                respond("""{"id":"dev-1","username":"operadora","role":"WRONG"}""")
            }
        }))
        try {
            assertFailsWith<AuthFailure> { api.login("operadora", "prueba-local") }
        } finally {
            api.close()
        }
        Unit
    }
}
