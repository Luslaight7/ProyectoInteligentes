package mx.inventariointeligente.shared

import io.ktor.client.HttpClient
import io.ktor.client.engine.mock.MockEngine
import io.ktor.client.engine.mock.respond
import io.ktor.http.HttpHeaders
import io.ktor.http.HttpMethod
import io.ktor.http.HttpStatusCode
import kotlinx.coroutines.runBlocking
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertTrue
import kotlin.test.fail

class InventoryApiTest {
    private val session = ActiveSession(UserProfile("user", "almacen", Role.ALM), 1800, "token-de-prueba")

    @Test
    fun readsAllPagesAndFetchesFreshDetailWithExactDecimal() = runBlocking {
        val offsets = mutableListOf<String>()
        val api = AuthApi("http://inventory.test", HttpClient(MockEngine { request ->
            assertEquals(HttpMethod.Get, request.method)
            assertEquals("Bearer token-de-prueba", request.headers[HttpHeaders.Authorization])
            when (request.url.encodedPath) {
                "/inventory/balances" -> {
                    assertEquals("100", request.url.parameters["limit"])
                    val offset = request.url.parameters["offset"].orEmpty()
                    offsets.add(offset)
                    when (offset) {
                        "0" -> respond((1..100).joinToString(prefix = "[", postfix = "]") { balance(it) })
                        "100" -> respond("[${balance(101)}]")
                        else -> fail("Página inesperada")
                    }
                }
                "/inventory/balances/101" -> respond(balance(101, "999999999999.999", 2))
                else -> fail("Ruta inesperada")
            }
        }))
        try {
            val balances = api.listBalances(session)
            assertEquals(listOf("0", "100"), offsets)
            assertEquals(101, balances.size)
            assertEquals("3.125", balances.last().quantity)
            val detail = api.getBalance(session, balances.last().materialId)
            assertEquals("999999999999.999", detail.quantity)
            assertEquals(2L, detail.version)
        } finally {
            api.close()
        }
    }

    @Test
    fun rejectedInventoryRequestSignalsExpiredSession() = runBlocking {
        val api = AuthApi("http://inventory.test", HttpClient(MockEngine {
            respond("""{"detail":"texto interno"}""", HttpStatusCode.Unauthorized)
        }))
        try {
            val failure = assertFailsWith<AuthFailure> { api.listBalances(session) }
            assertTrue(failure.sessionExpired)
            assertEquals("Tu sesión venció. Vuelve a iniciar sesión.", failure.message)
        } finally {
            api.close()
        }
    }

    private fun balance(id: Int, quantity: String = "3.125", version: Int = 1) =
        """{"material_id":"$id","sku":"MAT-$id","name":"Cable","unit":"m","is_active":true,"quantity":"$quantity","version":$version}"""
}
