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

class RecommendationApiTest {
    private val session = ActiveSession(UserProfile("user", "produccion", Role.PRO), 1800, "test-token")
    private val materialId = "a6287678-5a87-42f1-9cbe-6d12bb8c2e58"

    @Test
    fun queriesOperationalRecommendationsAndKeepsPartialZeroExplicit() = runBlocking {
        val api = AuthApi("http://inventory.test", HttpClient(MockEngine { request ->
            assertEquals(HttpMethod.Get, request.method)
            assertEquals("/replenishment/recommendations", request.url.encodedPath)
            assertEquals("Bearer test-token", request.headers[HttpHeaders.Authorization])
            assertEquals(materialId, request.url.parameters["material_id"])
            assertEquals("30", request.url.parameters["horizon"])
            assertEquals("operational", request.url.parameters["forecast_source"])
            respond(snapshot("partial", "0"))
        }))
        try {
            val result = api.getRecommendation(session, materialId)
            assertEquals("2026-12-02", result.localDay)
            val recommendation = result.recommendation
            assertEquals("Recomendación parcial", recommendation.status.label)
            assertEquals(RecommendationPriority.UNKNOWN, recommendation.displayPriority)
            assertEquals("Cantidad con los datos disponibles · 0 pza", recommendation.quantityLabel)
            assertEquals("Plazo de entrega · 3 días (configurado)", recommendation.lead.label)
            assertEquals("Faltan datos de demanda para el cálculo.",
                recommendationWarning(recommendation.warnings.single()))
        } finally {
            api.close()
        }
    }

    @Test
    fun priorityUsesTheServerValueAndDistinguishesNoNeedFromAnIncompleteEstimate() = runBlocking {
        val api = AuthApi("http://inventory.test", HttpClient(MockEngine { respond(snapshot("partial", "0")) }))
        try {
            val recommendation = api.getRecommendation(session, materialId).recommendation
            assertEquals(RecommendationPriority.HIGH, recommendation.copy(priority = "Alta").displayPriority)
            assertEquals(RecommendationPriority.MEDIUM, recommendation.copy(priority = "Media").displayPriority)
            assertEquals(RecommendationPriority.PREVENTIVE, recommendation.copy(priority = "Preventiva").displayPriority)
            assertEquals(RecommendationPriority.UNKNOWN, recommendation.copy(priority = "Desconocida").displayPriority)
            assertEquals(RecommendationPriority.NOT_NEEDED,
                recommendation.copy(status = RecommendationStatus.NO_NEED).displayPriority)
        } finally {
            api.close()
        }
    }

    @Test
    fun groupsAllUrgentMaterialsFirstAndOrdersThemByDeadline() = runBlocking {
        val api = AuthApi("http://inventory.test", HttpClient(MockEngine { respond(snapshot("calculable", "30")) }))
        try {
            val base = api.getRecommendation(session, materialId).recommendation
            val rows = listOf(
                MaterialRecommendation(base.copy(materialId = "media", priority = "Media"), "Terminal", "TER"),
                MaterialRecommendation(base.copy(materialId = "verde-a", priority = "Preventiva"), "Tuerca", "TUE"),
                MaterialRecommendation(base.copy(materialId = "verde-b", priority = "Preventiva"), "Abrazadera", "ABR"),
                MaterialRecommendation(base.copy(materialId = "urgente-hoy", priority = "Alta",
                    purchaseDeadline = "2026-12-03"), "Tornillo", "TOR"),
                MaterialRecommendation(base.copy(materialId = "urgente-vencida", priority = "Alta",
                    purchaseDeadline = "2026-12-02"), "Conector", "CON"),
                MaterialRecommendation(base.copy(materialId = "urgente-amarre", priority = "Alta",
                    purchaseDeadline = "2026-12-03"), "Amarre", "AMA"),
            )
            val groups = groupMaterialRecommendations(rows)
            assertEquals(listOf(RecommendationPriority.HIGH, RecommendationPriority.MEDIUM,
                RecommendationPriority.PREVENTIVE), groups.keys.toList())
            assertEquals(listOf("CON", "AMA", "TOR"), groups.getValue(RecommendationPriority.HIGH).map { it.sku })
            assertEquals(listOf("ABR", "TUE"), groups.getValue(RecommendationPriority.PREVENTIVE).map { it.sku })
            assertEquals("urgente-vencida", groups.getValue(RecommendationPriority.HIGH).first().recommendation.materialId)
        } finally {
            api.close()
        }
    }

    @Test
    fun openingTheSemaphoreRequestsAllOperationalMaterials() = runBlocking {
        val api = AuthApi("http://inventory.test", HttpClient(MockEngine { request ->
            assertEquals("/replenishment/recommendations", request.url.encodedPath)
            assertEquals(null, request.url.parameters["material_id"])
            assertEquals("operational", request.url.parameters["forecast_source"])
            respond(snapshot("calculable", "30"))
        }))
        try {
            val result = api.listRecommendations(session)
            assertEquals(materialId, result.recommendations.single().materialId)
        } finally {
            api.close()
        }
    }

    @Test
    fun missingQuantityStaysUnknownAndDecimalQuantityKeepsItsPrecision() = runBlocking {
        val api = AuthApi("http://inventory.test", HttpClient(MockEngine {
            respond(snapshot("not_calculable", null))
        }))
        val positiveApi = AuthApi("http://inventory.test", HttpClient(MockEngine {
            respond(snapshot("calculable", "1.375", unit = "kg"))
        }))
        try {
            val unknown = api.getRecommendation(session, materialId).recommendation
            assertEquals(null, unknown.quantity)
            assertEquals("Cantidad sugerida · No calculable", unknown.quantityLabel)
            val positive = positiveApi.getRecommendation(session, materialId).recommendation
            assertEquals("Cantidad sugerida · 1.375 kg", positive.quantityLabel)
        } finally {
            api.close()
            positiveApi.close()
        }
    }

    @Test
    fun unauthorizedRecommendationSignalsExpiredSession() = runBlocking {
        val api = AuthApi("http://inventory.test", HttpClient(MockEngine {
            respond("{}", HttpStatusCode.Unauthorized)
        }))
        try {
            val failure = assertFailsWith<AuthFailure> { api.getRecommendation(session, materialId) }
            assertTrue(failure.sessionExpired)
        } finally {
            api.close()
        }
    }

    private fun snapshot(status: String, quantity: String?, unit: String = "pza") = """
        {
          "local_day": "2026-12-02",
          "forecast_source": "operational",
          "recommendations": [{
            "material_id": "$materialId",
            "unit": "$unit",
            "status": "$status",
            "quantity": ${quantity?.let { "\"$it\"" } ?: "null"},
            "purchase_deadline": null,
            "priority": null,
            "uncovered_days": 0,
            "lead": {"days": 3, "source": "manual", "provisional": false},
            "warnings": ["incomplete_demand"]
          }]
        }
    """.trimIndent()
}
