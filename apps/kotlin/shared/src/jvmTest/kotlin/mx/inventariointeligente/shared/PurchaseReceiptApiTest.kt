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
import kotlin.test.assertFalse
import kotlin.test.assertNotNull
import kotlin.test.assertNull
import kotlin.test.assertTrue

class PurchaseReceiptApiTest {
    private val session = ActiveSession(UserProfile("warehouse", "almacen", Role.ALM), 1800, "test-token")
    private val input = PurchaseReceiptInput("partida-1", "4", "pza", "RECEP-01", "Entrega física de prueba")

    @Test
    fun confirmsPartialReceiptAndRetriesWithSameBodyAndKey() = runBlocking {
        val attempt = PendingPurchaseReceipt("pedido-1", input)
        val statuses = listOf(HttpStatusCode.ServiceUnavailable, HttpStatusCode.Created, HttpStatusCode.OK)
        var calls = 0
        val api = AuthApi("http://inventory.test", HttpClient(MockEngine { request ->
            assertEquals(HttpMethod.Post, request.method)
            assertEquals("/purchase-orders/pedido-1/receipts", request.url.encodedPath)
            assertEquals("Bearer test-token", request.headers[HttpHeaders.Authorization])
            assertEquals(attempt.key, request.headers["Idempotency-Key"])
            assertEquals(
                """{"line_id":"partida-1","quantity":"4","unit":"pza","reference":"RECEP-01","reason":"Entrega física de prueba"}""",
                (request.body as TextContent).text,
            )
            respond("""{"receipt":${receiptJson(attempt.key)},"order":$partialOrderJson}""", statuses[calls++])
        }))
        try {
            assertFailsWith<AuthFailure> { api.registerPurchaseReceipt(session, attempt) }
            val result = api.registerPurchaseReceipt(session, attempt)
            val replay = api.registerPurchaseReceipt(session, attempt)
            assertEquals(result, replay)
            assertEquals("movimiento-1", result.receipt.movementId)
            assertEquals(PURCHASE_PARTIALLY_RECEIVED, result.order.status)
            assertEquals("4", result.order.lines.single().receivedQuantity)
            assertEquals("6", result.order.lines.single().pendingQuantity)
            assertEquals(3, calls)
        } finally {
            api.close()
        }
    }

    @Test
    fun readsReceiptHistoryToReconcilePreviousAttempt() = runBlocking {
        val api = AuthApi("http://inventory.test", HttpClient(MockEngine { request ->
            assertEquals(HttpMethod.Get, request.method)
            assertEquals("/purchase-orders/pedido-1/receipts", request.url.encodedPath)
            assertEquals("100", request.url.parameters["limit"])
            assertEquals("0", request.url.parameters["offset"])
            assertEquals("Bearer test-token", request.headers[HttpHeaders.Authorization])
            respond("[${receiptJson("test-key")}]")
        }))
        try {
            val receipt = api.listPurchaseReceipts(session, "pedido-1").single()
            assertEquals("RECEP-01", receipt.reference)
            assertEquals("4", receipt.quantity)
        } finally {
            api.close()
        }
    }

    @Test
    fun handlesConflictIfPendingQuantityChangesBeforeReceiving() = runBlocking {
        val api = AuthApi("http://inventory.test", HttpClient(MockEngine {
            respond("""{"detail":"La recepción supera el saldo pendiente"}""", HttpStatusCode.Conflict)
        }))
        try {
            val failure = assertFailsWith<PurchaseOrderRejected> {
                api.registerPurchaseReceipt(session, PendingPurchaseReceipt("pedido-1", input))
            }
            assertEquals("La recepción supera el saldo pendiente.", failure.message)
        } finally {
            api.close()
        }
    }

    @Test
    fun checksExactQuantityAndReceivableRolesAndStates() {
        val line = PurchaseOrderLine("partida-1", "mat-1", "kg", "999999999999.999", "0", "0", "999999999999.998", null)
        assertTrue(line.hasPendingReceipt)
        assertFalse(line.copy(pendingQuantity = "0.000").hasPendingReceipt)
        assertNull(purchaseReceiptValidation(input.copy(quantity = "999999999999.998", unit = "kg"), line))
        assertNotNull(purchaseReceiptValidation(input.copy(quantity = "999999999999.999", unit = "kg"), line))
        assertNotNull(purchaseReceiptValidation(input.copy(unit = "kg", reference = ""), line))
        assertTrue(Role.ADM.canReceivePurchaseOrders)
        assertTrue(Role.ALM.canReceivePurchaseOrders)
        assertFalse(Role.COM.canReceivePurchaseOrders)
        assertFalse(Role.PRO.canReceivePurchaseOrders)
        val order = PurchaseOrder("pedido-1", "ORD-01", "prov-1", "Proveedor", "2026-12-02", PURCHASE_PENDING, listOf(line))
        assertTrue(order.acceptsReceipts)
        assertTrue(order.copy(status = PURCHASE_PARTIALLY_RECEIVED).acceptsReceipts)
        assertFalse(order.copy(status = PURCHASE_REGISTERED).acceptsReceipts)
        assertFalse(order.copy(status = "Recibido").acceptsReceipts)
    }

    private fun receiptJson(key: String) = """
        {"id":"recepcion-1","line_id":"partida-1","quantity":"4","unit":"pza","reference":"RECEP-01",
         "idempotency_key":"$key","movement_id":"movimiento-1"}
    """.trimIndent()

    private val partialOrderJson = """
        {"id":"pedido-1","external_reference":"ORD-01","supplier_id":"prov-1","supplier_name":"Proveedor",
         "ordered_on":"2026-12-02","status":"Parcialmente recibido",
         "lines":[{"id":"partida-1","material_id":"mat-1","unit":"pza","ordered_quantity":"10","received_quantity":"4",
                   "cancelled_quantity":"0","pending_quantity":"6","expected_on":null}]}
    """.trimIndent()
}
