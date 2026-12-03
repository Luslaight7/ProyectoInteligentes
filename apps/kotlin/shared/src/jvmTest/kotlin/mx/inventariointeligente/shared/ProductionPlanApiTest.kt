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
import kotlin.test.fail

class ProductionPlanApiTest {
    private val session = ActiveSession(UserProfile("user", "compras", Role.COM), 1800, "test-token")

    @Test
    fun readsProductLabelsAndListsPlansWithTheirOwnBomVersions() = runBlocking {
        val api = AuthApi("http://inventory.test", HttpClient(MockEngine { request ->
            assertEquals(HttpMethod.Get, request.method)
            assertEquals("Bearer test-token", request.headers[HttpHeaders.Authorization])
            assertEquals("100", request.url.parameters["limit"])
            assertEquals("0", request.url.parameters["offset"])
            when (request.url.encodedPath) {
                "/products" -> respond("""[{"id":"prod-1","sku":"TAB-01","name":"Tablero","is_active":true}]""")
                "/production-plans" -> respond("[${plan("plan-1", 1)},${plan("plan-2", 2)}]")
                else -> fail("Ruta inesperada")
            }
        }))
        try {
            assertEquals("TAB-01 · Tablero", api.listFinishedProducts(session).single().label)
            val plans = api.listProductionPlans(session)
            assertEquals(listOf("BOM v1", "BOM v2"), plans.map { it.bomLabel })
            assertEquals(listOf("bom-1", "bom-2"), plans.map { it.bomVersionId })
        } finally {
            api.close()
        }
    }

    @Test
    fun detailPreservesTheExactQuantitiesReturnedByFastApi() = runBlocking {
        val api = AuthApi("http://inventory.test", HttpClient(MockEngine { request ->
            assertEquals("/production-plans/plan-1", request.url.encodedPath)
            respond(plan("plan-1", 1))
        }))
        try {
            val detail = api.getProductionPlan(session, "plan-1")
            val requirement = detail.requirements.single()
            assertEquals("En proceso", detail.status)
            assertEquals("BOM v1", detail.bomLabel)
            assertEquals("1.375", requirement.quantityPerProduct)
            assertEquals("2.750", requirement.requiredQuantity)
            assertEquals("1.125", requirement.consumedQuantity)
            assertEquals("1.625", requirement.pendingQuantity)
            assertEquals("0", requirement.excessQuantity)
        } finally {
            api.close()
        }
    }

    @Test
    fun rejectsWrongDetailAndReportsSessionExpiry() = runBlocking {
        val api = AuthApi("http://inventory.test", HttpClient(MockEngine { request ->
            if (request.url.encodedPath == "/production-plans") respond("{}", HttpStatusCode.Unauthorized)
            else respond(plan("plan-other", 2))
        }))
        try {
            assertTrue(assertFailsWith<AuthFailure> { api.listProductionPlans(session) }.sessionExpired)
            assertEquals("El servidor devolvió un plan inesperado.",
                assertFailsWith<AuthFailure> { api.getProductionPlan(session, "plan-1") }.message)
        } finally {
            api.close()
        }
    }

    @Test
    fun readsCurrentAndHistoricalBomsFromTheSelectedProduct() = runBlocking {
        val api = AuthApi("http://inventory.test", HttpClient(MockEngine { request ->
            assertEquals(HttpMethod.Get, request.method)
            assertEquals("/products/prod-1/bom-versions", request.url.encodedPath)
            assertEquals("Bearer test-token", request.headers[HttpHeaders.Authorization])
            respond("""
                [{"id":"bom-1","product_id":"prod-1","version_number":1,"is_active":false},
                 {"id":"bom-2","product_id":"prod-1","version_number":2,"is_active":true}]
            """.trimIndent())
        }))
        try {
            val versions = api.listProductionBoms(session, "prod-1")
            assertEquals(listOf(1, 2), versions.map { it.versionNumber })
            assertEquals("bom-2", versions.single { it.isActive }.id)
        } finally {
            api.close()
        }
    }

    @Test
    fun createsWithServerAssignedBomAndRetainsTheRequestOnRetry() = runBlocking {
        val production = ActiveSession(UserProfile("production", "produccion", Role.PRO), 1800, "production-token")
        val input = ProductionPlanInput("prod-1", 2, "2026-12-03", "Plan de práctica")
        val pending = PendingProductionPlan(input)
        val statuses = listOf(HttpStatusCode.ServiceUnavailable, HttpStatusCode.Created, HttpStatusCode.OK)
        var calls = 0
        val api = AuthApi("http://inventory.test", HttpClient(MockEngine { request ->
            assertEquals(HttpMethod.Post, request.method)
            assertEquals("/production-plans", request.url.encodedPath)
            assertEquals("Bearer production-token", request.headers[HttpHeaders.Authorization])
            assertEquals(pending.key, request.headers["Idempotency-Key"])
            assertEquals("""{"product_id":"prod-1","quantity":2,"planned_on":"2026-12-03","reason":"Plan de práctica"}""",
                (request.body as TextContent).text)
            respond(plan("plan-3", 2, date = "2026-12-03", status = PRODUCTION_PLANNED), statuses[calls++])
        }))
        try {
            assertFailsWith<AuthFailure> { api.createProductionPlan(production, pending) }
            val created = api.createProductionPlan(production, pending)
            val replay = api.createProductionPlan(production, pending)
            assertEquals(created, replay)
            assertEquals("BOM v2", created.bomLabel)
            assertEquals(PRODUCTION_PLANNED, created.status)
            assertEquals(3, calls)
        } finally {
            api.close()
        }
    }

    @Test
    fun reportsMissingBomAndChecksFormAndRole() = runBlocking {
        val input = ProductionPlanInput("prod-1", 1, "2026-12-03", "Plan de práctica")
        val api = AuthApi("http://inventory.test", HttpClient(MockEngine {
            respond("""{"detail":"El producto necesita una BOM vigente"}""", HttpStatusCode.Conflict)
        }))
        try {
            val failure = assertFailsWith<ProductionPlanRejected> {
                api.createProductionPlan(session, PendingProductionPlan(input))
            }
            assertEquals("El producto necesita una BOM vigente.", failure.message)
            assertNull(productionPlanValidation(input))
            assertNotNull(productionPlanValidation(input.copy(quantity = 0)))
            assertNotNull(productionPlanValidation(input.copy(plannedOn = "03/12/2026")))
            assertNotNull(productionPlanValidation(input.copy(reason = "")))
            assertTrue(Role.ADM.canManageProductionPlans)
            assertTrue(Role.PRO.canManageProductionPlans)
            assertFalse(Role.COM.canManageProductionPlans)
            assertFalse(Role.ALM.canManageProductionPlans)
        } finally {
            api.close()
        }
    }

    @Test
    fun mapsOnlyTheAllowedTransitionsForEachRoleAndStatus() {
        for (role in listOf(Role.ADM, Role.PRO)) {
            assertEquals(listOf(ProductionTransition.START, ProductionTransition.CANCEL),
                productionTransitions(role, PRODUCTION_PLANNED))
            assertEquals(listOf(ProductionTransition.COMPLETE), productionTransitions(role, PRODUCTION_IN_PROGRESS))
            assertTrue(productionTransitions(role, PRODUCTION_COMPLETED).isEmpty())
            assertTrue(productionTransitions(role, PRODUCTION_CANCELLED).isEmpty())
        }
        assertTrue(productionTransitions(Role.ALM, PRODUCTION_PLANNED).isEmpty())
        assertTrue(productionTransitions(Role.COM, PRODUCTION_IN_PROGRESS).isEmpty())
    }

    @Test
    fun sendsEachTransitionAndReusesItsKeyAndReasonOnRetry() = runBlocking {
        val admin = ActiveSession(UserProfile("admin", "administracion", Role.ADM), 1800, "admin-token")
        for (action in ProductionTransition.entries) {
            val pending = PendingProductionTransition("plan-1", action, ProductionTransitionInput("Práctica de producción"))
            var calls = 0
            val api = AuthApi("http://inventory.test", HttpClient(MockEngine { request ->
                assertEquals(HttpMethod.Post, request.method)
                assertEquals("/production-plans/plan-1/transitions/${action.path}", request.url.encodedPath)
                assertEquals("Bearer admin-token", request.headers[HttpHeaders.Authorization])
                assertEquals(pending.key, request.headers["Idempotency-Key"])
                assertEquals("""{"reason":"Práctica de producción"}""", (request.body as TextContent).text)
                if (calls++ == 0) respond("{}", HttpStatusCode.ServiceUnavailable)
                else respond(plan("plan-1", 2, status = action.to))
            }))
            try {
                assertFailsWith<AuthFailure> { api.transitionProductionPlan(admin, pending) }
                val changed = api.transitionProductionPlan(admin, pending)
                assertEquals(action.to, changed.status)
                assertEquals("bom-2", changed.bomVersionId)
                assertEquals(2, calls)
            } finally {
                api.close()
            }
        }
    }

    @Test
    fun rejectsAStatusConflictForAPlanChangedSinceItWasRead() = runBlocking {
        val api = AuthApi("http://inventory.test", HttpClient(MockEngine {
            respond("""{"detail":"La transición no corresponde al estado actual del plan"}""", HttpStatusCode.Conflict)
        }))
        try {
            val attempt = PendingProductionTransition("plan-1", ProductionTransition.START, ProductionTransitionInput("Motivo"))
            val failure = assertFailsWith<ProductionPlanRejected> { api.transitionProductionPlan(session, attempt) }
            assertEquals("La acción no corresponde al estado actual del plan.", failure.message)
        } finally {
            api.close()
        }
    }

    private fun plan(id: String, version: Int, date: String = "2026-11-30", status: String = "En proceso") = """
        {"id":"$id","product_id":"prod-1","bom_version_id":"bom-$version","bom_version_number":$version,
         "quantity":2,"planned_on":"$date","status":"$status",
         "requirements":[{"material_id":"mat-1","unit":"kg","quantity_per_product":"1.375",
                          "required_quantity":"2.750","consumed_quantity":"1.125",
                          "pending_quantity":"1.625","excess_quantity":"0"}]}
    """.trimIndent()
}
