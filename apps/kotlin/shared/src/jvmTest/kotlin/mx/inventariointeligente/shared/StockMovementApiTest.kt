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
import kotlin.test.assertNotEquals
import kotlin.test.assertNotNull
import kotlin.test.assertNull

class StockMovementApiTest {
    private val session = ActiveSession(UserProfile("user", "almacen", Role.ALM), 1800, "test-token")
    private val materialId = "a6287678-5a87-42f1-9cbe-6d12bb8c2e58"
    private val input = StockMovementInput(materialId, StockMovementKind.EXIT, "1.375", "kg", "PR-01", "Prueba de salida")

    @Test
    fun retriesTheSameMovementAfterAnUncertainResponse() = runBlocking {
        val attempt = PendingStockMovement(input)
        assertNotEquals(attempt.key, PendingStockMovement(input).key)
        val statuses = listOf(HttpStatusCode.ServiceUnavailable, HttpStatusCode.Created, HttpStatusCode.OK)
        var requestCount = 0
        val api = AuthApi("http://inventory.test", HttpClient(MockEngine { request ->
            assertEquals(HttpMethod.Post, request.method)
            assertEquals("/inventory/movements", request.url.encodedPath)
            assertEquals("Bearer test-token", request.headers[HttpHeaders.Authorization])
            assertEquals(attempt.key, request.headers["Idempotency-Key"])
            assertEquals(
                """{"material_id":"$materialId","kind":"salida","quantity":"1.375","unit":"kg","reference":"PR-01","reason":"Prueba de salida"}""",
                (request.body as TextContent).text,
            )
            val body = """{"id":"mov-1","material_id":"$materialId","idempotency_key":"${attempt.key}","balance_after":"10.625"}"""
            respond(body, statuses[requestCount++])
        }))
        try {
            assertFailsWith<AuthFailure> { api.registerMovement(session, attempt) }
            val first = api.registerMovement(session, attempt)
            val replay = api.registerMovement(session, attempt)
            assertEquals(first, replay)
            assertEquals("10.625", replay.balanceAfter)
            assertEquals(3, requestCount)
        } finally {
            api.close()
        }
    }

    @Test
    fun recognizesDefinitiveInsufficientStock() = runBlocking {
        val api = AuthApi("http://inventory.test", HttpClient(MockEngine {
            respond("""{"detail":"Existencias insuficientes; no se registró la salida"}""", HttpStatusCode.Conflict)
        }))
        try {
            val failure = assertFailsWith<StockMovementRejected> {
                api.registerMovement(session, PendingStockMovement(input))
            }
            assertEquals("Existencias insuficientes. El saldo no cambió.", failure.message)
        } finally {
            api.close()
        }
    }

    @Test
    fun validatesPositiveExactQuantitiesAndRequiredTraceability() {
        assertNull(movementValidation(input))
        assertNull(movementValidation(input.copy(unit = "pza", quantity = "12")))
        for (amount in listOf("0", "-1", "1.1234", "1e3", "1000000000000")) {
            assertNotNull(movementValidation(input.copy(quantity = amount)))
        }
        assertNotNull(movementValidation(input.copy(unit = "pza")))
        assertNotNull(movementValidation(input.copy(reference = "")))
        assertNotNull(movementValidation(input.copy(reason = "x")))
    }
}
