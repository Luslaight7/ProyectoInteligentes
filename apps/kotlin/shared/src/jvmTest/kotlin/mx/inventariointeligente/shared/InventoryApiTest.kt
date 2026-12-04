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
import kotlin.test.assertTrue
import kotlin.test.fail

class InventoryApiTest {
    private val session = ActiveSession(UserProfile("user", "almacen", Role.ALM), 1800, "token-de-prueba")

    @Test
    fun createsOneMaterialAndOpensItsZeroBalance() = runBlocking {
        val admin = ActiveSession(UserProfile("admin", "admincompras", Role.ADM), 1800, "token-admin")
        val api = AuthApi("http://inventory.test", HttpClient(MockEngine { request ->
            assertEquals("Bearer token-admin", request.headers[HttpHeaders.Authorization])
            when (request.url.encodedPath) {
                "/materials" -> {
                    assertEquals(HttpMethod.Post, request.method)
                    assertEquals("""{"sku":"MAT-5","name":"Cable","unit":"m"}""", (request.body as TextContent).text)
                    respond("""{"id":"5","sku":"MAT-5","name":"Cable","unit":"m","is_active":true}""",
                        HttpStatusCode.Created)
                }
                "/inventory/balances/5" -> {
                    assertEquals(HttpMethod.Get, request.method)
                    respond(balance(5, "0", 0))
                }
                else -> fail("Ruta inesperada")
            }
        }))
        try {
            val materialId = api.createMaterial(admin, MaterialCreateInput("MAT-5", "Cable", "m"))
            assertEquals("5", materialId)
            assertEquals("0", api.getBalance(admin, materialId).quantity)
        } finally {
            api.close()
        }
    }

    @Test
    fun explainsWhenThePartNumberAlreadyExists() = runBlocking {
        val admin = ActiveSession(UserProfile("admin", "admincompras", Role.ADM), 1800, "token-admin")
        val api = AuthApi("http://inventory.test", HttpClient(MockEngine { respond("{}", HttpStatusCode.Conflict) }))
        try {
            val issue = assertFailsWith<AuthFailure> {
                api.createMaterial(admin, MaterialCreateInput("MAT-5", "Cable", "m"))
            }
            assertTrue(issue.message.orEmpty().contains("Ya existe un material"))
        } finally {
            api.close()
        }
    }

    @Test
    fun validatesPartNumberAndMaterialName() {
        val valid = MaterialCreateInput("MAT-5", "Cable", "m")
        assertEquals(null, materialCreateError(valid))
        assertTrue(materialCreateError(valid.copy(sku = "MAT 5")) != null)
        assertTrue(materialCreateError(valid.copy(sku = "A".repeat(41))) != null)
        assertTrue(materialCreateError(valid.copy(name = "")) != null)
    }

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
