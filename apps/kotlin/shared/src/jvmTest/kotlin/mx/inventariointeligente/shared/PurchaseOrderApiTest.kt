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

class PurchaseOrderApiTest {
    private val session = ActiveSession(UserProfile("user", "compras", Role.COM), 1800, "test-token")
    private val input = PurchaseOrderInput("EXTERNO-01", "proveedor-1", "2026-12-02", listOf(
        PurchaseLineInput("material-1", "pza", "2", "2026-12-04"),
        PurchaseLineInput("material-2", "kg", "1.375", null),
    ), "Registro de una compra externa")

    @Test
    fun loadsActiveSuppliersForManualSelection() = runBlocking {
        val api = AuthApi("http://inventory.test", HttpClient(MockEngine { request ->
            assertEquals(HttpMethod.Get, request.method)
            assertEquals("/suppliers", request.url.encodedPath)
            assertEquals("true", request.url.parameters["is_active"])
            assertEquals("100", request.url.parameters["limit"])
            assertEquals("Bearer test-token", request.headers[HttpHeaders.Authorization])
            respond("""[{"id":"proveedor-1","code":"P-01","name":"Proveedor elegido","is_active":true}]""")
        }))
        try {
            assertEquals(listOf(Supplier("proveedor-1", "P-01", "Proveedor elegido")),
                api.listActiveSuppliers(session))
        } finally {
            api.close()
        }
    }

    @Test
    fun sendsAllLinesAndCanReplayTheSameRegistration() = runBlocking {
        val attempt = PendingPurchaseOrder(input)
        val statuses = listOf(HttpStatusCode.ServiceUnavailable, HttpStatusCode.OK)
        var calls = 0
        val api = AuthApi("http://inventory.test", HttpClient(MockEngine { request ->
            assertEquals(HttpMethod.Post, request.method)
            assertEquals("/purchase-orders", request.url.encodedPath)
            assertEquals("Bearer test-token", request.headers[HttpHeaders.Authorization])
            assertEquals(attempt.key, request.headers["Idempotency-Key"])
            val body = (request.body as TextContent).text
            assertEquals("""
                {"external_reference":"EXTERNO-01","supplier_id":"proveedor-1","ordered_on":"2026-12-02","lines":[{"material_id":"material-1","unit":"pza","ordered_quantity":"2","expected_on":"2026-12-04"},{"material_id":"material-2","unit":"kg","ordered_quantity":"1.375","expected_on":null}],"reason":"Registro de una compra externa"}
            """.trimIndent(), body)
            respond("""
                {"id":"pedido-1","external_reference":"EXTERNO-01","supplier_id":"proveedor-1",
                 "supplier_name":"Proveedor elegido","ordered_on":"2026-12-02","status":"Registrado",
                 "lines":[{"id":"partida-1","material_id":"material-1","unit":"pza","ordered_quantity":"2","received_quantity":"0","cancelled_quantity":"0","pending_quantity":"2","expected_on":"2026-12-04"},
                          {"id":"partida-2","material_id":"material-2","unit":"kg","ordered_quantity":"1.375","received_quantity":"0","cancelled_quantity":"0","pending_quantity":"1.375","expected_on":null}]}
            """.trimIndent(), statuses[calls++])
        }))
        try {
            assertFailsWith<AuthFailure> { api.registerPurchaseOrder(session, attempt) }
            val order = api.registerPurchaseOrder(session, attempt)
            assertEquals("Registrado", order.status)
            assertEquals(listOf("2", "1.375"), order.lines.map { it.pendingQuantity })
            assertEquals(2, calls)
        } finally {
            api.close()
        }
    }

    @Test
    fun duplicateOrIncompatibleOrderIsRejected() = runBlocking {
        val api = AuthApi("http://inventory.test", HttpClient(MockEngine {
            respond("{}", HttpStatusCode.Conflict)
        }))
        try {
            assertFailsWith<PurchaseOrderRejected> { api.registerPurchaseOrder(session, PendingPurchaseOrder(input)) }
        } finally {
            api.close()
        }
        Unit
    }

    @Test
    fun validatesRequiredOrderAndLineData() {
        assertNull(purchaseOrderValidation(input))
        assertNotNull(purchaseOrderValidation(input.copy(lines = emptyList())))
        assertNotNull(purchaseOrderValidation(input.copy(orderedOn = "02/12/2026")))
        assertNotNull(purchaseOrderValidation(input.copy(orderedOn = "2026-12-05")))
        assertNotNull(purchaseLineValidation(input.lines.first().copy(quantity = "1.5")))
    }

    @Test
    fun emptyOrdersListCompletesWithoutRequestingAnotherPage() = runBlocking {
        var requests = 0
        val api = AuthApi("http://inventory.test", HttpClient(MockEngine { request ->
            requests++
            assertEquals("/purchase-orders", request.url.encodedPath)
            assertEquals("0", request.url.parameters["offset"])
            respond("[]")
        }))
        try {
            assertTrue(api.listPurchaseOrders(session).isEmpty())
            assertEquals(1, requests)
        } finally {
            api.close()
        }
    }

    @Test
    fun listsAndReadsTheCurrentOrderForWarehouse() = runBlocking {
        val warehouse = ActiveSession(UserProfile("warehouse", "almacen", Role.ALM), 1800, "warehouse-token")
        val api = AuthApi("http://inventory.test", HttpClient(MockEngine { request ->
            assertEquals(HttpMethod.Get, request.method)
            assertEquals("Bearer warehouse-token", request.headers[HttpHeaders.Authorization])
            when (request.url.encodedPath) {
                "/purchase-orders" -> {
                    assertEquals("0", request.url.parameters["offset"])
                    assertEquals("100", request.url.parameters["limit"])
                    respond("[${orderJson(PURCHASE_REGISTERED)}]")
                }
                "/purchase-orders/pedido-1" -> respond(orderJson(PURCHASE_PENDING))
                else -> error("Ruta inesperada")
            }
        }))
        try {
            val order = api.listPurchaseOrders(warehouse).single()
            assertEquals(PURCHASE_REGISTERED, order.status)
            val detail = api.getPurchaseOrder(warehouse, order.id)
            assertEquals(PURCHASE_PENDING, detail.status)
            assertEquals("0", detail.lines.single().receivedQuantity)
            assertEquals("10", detail.lines.single().pendingQuantity)
            assertEquals(null, detail.lines.single().expectedOn)
        } finally {
            api.close()
        }
    }

    @Test
    fun activationKeepsTheSameReasonAndKeyOnRetry() = runBlocking {
        val attempt = PendingPurchaseActivation("pedido-1", PurchaseActivationInput("Confirmación de la compra"))
        var calls = 0
        val api = AuthApi("http://inventory.test", HttpClient(MockEngine { request ->
            assertEquals(HttpMethod.Post, request.method)
            assertEquals("/purchase-orders/pedido-1/activate", request.url.encodedPath)
            assertEquals("Bearer test-token", request.headers[HttpHeaders.Authorization])
            assertEquals(attempt.key, request.headers["Idempotency-Key"])
            assertEquals("""{"reason":"Confirmación de la compra"}""", (request.body as TextContent).text)
            if (calls++ == 0) respond("{}", HttpStatusCode.ServiceUnavailable)
            else respond(orderJson(PURCHASE_PENDING))
        }))
        try {
            assertFailsWith<AuthFailure> { api.activatePurchaseOrder(session, attempt) }
            val activated = api.activatePurchaseOrder(session, attempt)
            assertEquals(PURCHASE_PENDING, activated.status)
            assertEquals("10", activated.lines.single().pendingQuantity)
            assertEquals(2, calls)
        } finally {
            api.close()
        }
    }

    @Test
    fun obsoleteActivationIsRejectedAndRolesMatchPurchasingPermissions() = runBlocking {
        val api = AuthApi("http://inventory.test", HttpClient(MockEngine {
            respond("{}", HttpStatusCode.Conflict)
        }))
        try {
            assertFailsWith<PurchaseOrderRejected> {
                api.activatePurchaseOrder(session, PendingPurchaseActivation("pedido-1", PurchaseActivationInput("Motivo")))
            }
            assertTrue(Role.ADM.canManagePurchaseOrders)
            assertTrue(Role.COM.canManagePurchaseOrders)
            assertTrue(Role.ALM.canReadPurchaseOrders)
            assertFalse(Role.ALM.canManagePurchaseOrders)
            assertFalse(Role.PRO.canReadPurchaseOrders)
            assertFalse(Role.PRO.canManagePurchaseOrders)
        } finally {
            api.close()
        }
    }

    private fun orderJson(status: String) = """
        {"id":"pedido-1","external_reference":"EXTERNO-01","supplier_id":"proveedor-1",
         "supplier_name":"Proveedor elegido","ordered_on":"2026-12-02","status":"$status",
         "lines":[{"id":"partida-1","material_id":"material-1","unit":"pza","ordered_quantity":"10",
                   "received_quantity":"0","cancelled_quantity":"0","pending_quantity":"10","expected_on":null}]}
    """.trimIndent()
}
