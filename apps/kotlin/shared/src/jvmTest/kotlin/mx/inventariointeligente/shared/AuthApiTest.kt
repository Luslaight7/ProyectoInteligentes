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
import kotlin.test.fail

class AuthApiTest {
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
