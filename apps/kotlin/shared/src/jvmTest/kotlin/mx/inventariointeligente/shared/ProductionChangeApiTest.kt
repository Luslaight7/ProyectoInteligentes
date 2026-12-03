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

class ProductionChangeApiTest {
    private val requester = ActiveSession(UserProfile("requester", "solicitante", Role.ADM), 1800, "request-token")
    private val reviewer = ActiveSession(UserProfile("reviewer", "revisor", Role.ADM), 1800, "review-token")
    private val proposal = ProductionChangeProposal(quantity = 4)
    private val input = ProductionChangeInput(ProductionChangeAction.MODIFY, "Aumentar producción", proposal)
    private val plan = ProductionPlan("plan-1", "prod-1", "bom-2", 2, 3,
        "2026-12-03", PRODUCTION_IN_PROGRESS, emptyList())

    @Test
    fun requestsOnlyProposedFieldsAndRetriesWithSameKey() = runBlocking {
        val attempt = PendingProductionChange.Request(plan.id, input)
        var calls = 0
        val api = AuthApi("http://inventory.test", HttpClient(MockEngine { request ->
            assertEquals(HttpMethod.Post, request.method)
            assertEquals("/production-plans/plan-1/change-requests", request.url.encodedPath)
            assertEquals("Bearer request-token", request.headers[HttpHeaders.Authorization])
            assertEquals(attempt.key, request.headers["Idempotency-Key"])
            assertEquals("""{"action":"modify","reason":"Aumentar producción","changes":{"quantity":4}}""",
                (request.body as TextContent).text)
            if (calls++ == 0) respond("{}", HttpStatusCode.ServiceUnavailable)
            else respond(changeJson, HttpStatusCode.OK)
        }))
        try {
            assertFailsWith<AuthFailure> { api.submitProductionChange(requester, attempt) }
            val requested = api.submitProductionChange(requester, attempt)
            assertEquals(2, calls)
            assertEquals(ProductionChangeStatus.PENDING, requested.status)
            assertEquals(proposal, requested.proposed)
        } finally {
            api.close()
        }
    }

    @Test
    fun requestsCancellationWithoutCreatingAnEmptyProposal() = runBlocking {
        val attempt = PendingProductionChange.Request(plan.id, ProductionChangeInput(ProductionChangeAction.CANCEL, "Motivo"))
        val api = AuthApi("http://inventory.test", HttpClient(MockEngine { request ->
            assertEquals("""{"action":"cancel","reason":"Motivo"}""", (request.body as TextContent).text)
            respond(changeJson.replace("\"modify\"", "\"cancel\"").replace("{\"quantity\":4}", "{}"),
                HttpStatusCode.Created)
        }))
        try {
            assertEquals(ProductionChangeAction.CANCEL, api.submitProductionChange(requester, attempt).action)
        } finally {
            api.close()
        }
    }

    @Test
    fun readsReviewEligibilityAndSubmitsEitherDecision() = runBlocking {
        for (decision in ProductionChangeDecision.entries) {
            val attempt = PendingProductionChange.Review(plan.id, "change-1", decision,
                ProductionChangeReviewInput("Revisión independiente"))
            val api = AuthApi("http://inventory.test", HttpClient(MockEngine { request ->
                when (request.method) {
                    HttpMethod.Get -> {
                        assertEquals("/production-plans/plan-1/change-requests", request.url.encodedPath)
                        assertEquals("100", request.url.parameters["limit"])
                        respond("[$changeJson]")
                    }
                    else -> {
                        assertEquals(HttpMethod.Post, request.method)
                        assertEquals("/production-plans/plan-1/change-requests/change-1/${decision.path}",
                            request.url.encodedPath)
                        assertEquals("Bearer review-token", request.headers[HttpHeaders.Authorization])
                        assertEquals(attempt.key, request.headers["Idempotency-Key"])
                        assertEquals("""{"reason":"Revisión independiente"}""", (request.body as TextContent).text)
                        respond(changeJson.replace("\"Pendiente\"", "\"${decision.status.label}\""))
                    }
                }
            }))
            try {
                val change = api.listProductionChanges(reviewer, plan.id).single()
                assertFalse(change.canBeReviewedBy(requester.profile))
                assertFalse(change.canBeReviewedBy(UserProfile("operator", "operadora", Role.PRO)))
                assertTrue(change.canBeReviewedBy(reviewer.profile))
                val reviewed = api.submitProductionChange(reviewer, attempt)
                assertEquals(decision.status, reviewed.status)
                assertFalse(reviewed.canBeReviewedBy(reviewer.profile))
            } finally {
                api.close()
            }
        }
    }

    @Test
    fun explainsRevisionConflictAndPreservesFormRules() = runBlocking {
        val api = AuthApi("http://inventory.test", HttpClient(MockEngine {
            respond("""{"detail":"El plan cambió desde la solicitud. Revisa el estado y presenta una solicitud nueva.","status":"Pendiente"}""",
                HttpStatusCode.Conflict)
        }))
        try {
            val attempt = PendingProductionChange.Review(plan.id, "change-1", ProductionChangeDecision.APPROVE,
                ProductionChangeReviewInput("Revisión independiente"))
            assertTrue(assertFailsWith<ProductionPlanRejected> {
                api.submitProductionChange(reviewer, attempt)
            }.message.orEmpty().contains("Sigue pendiente"))
            assertNull(productionChangeValidation(input, plan))
            assertNotNull(productionChangeValidation(input.copy(changes = ProductionChangeProposal(quantity = 3)), plan))
            assertNotNull(productionChangeValidation(input.copy(changes = ProductionChangeProposal(plannedOn = "03/12/2026")), plan))
            assertFalse(canRequestProductionChange(Role.ADM, plan.copy(status = PRODUCTION_PLANNED)))
            assertFalse(canRequestProductionChange(Role.COM, plan))
            assertTrue(canRequestProductionChange(Role.PRO, plan))
        } finally {
            api.close()
        }
    }

    private val changeJson = """
        {"id":"change-1","plan_id":"plan-1","action":"modify","proposed":{"quantity":4},
         "reason":"Aumentar producción","status":"Pendiente","requester_id":"requester","review_reason":null}
    """.trimIndent()
}
