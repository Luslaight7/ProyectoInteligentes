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
import kotlin.test.assertFalse
import kotlin.test.assertIs
import kotlin.test.assertTrue
import kotlin.test.fail

class InboxApiTest {
    private val session = ActiveSession(UserProfile("user", "compras", Role.COM), 1800, "test-token")
    private val evaluated = "2026-12-01T16:00:00Z"

    @Test
    fun readsPersonalInboxAndResolvesEachKindOfDetail() = runBlocking {
        val api = AuthApi("http://inventory.test", HttpClient(MockEngine { request ->
            assertEquals(HttpMethod.Get, request.method)
            assertEquals("Bearer test-token", request.headers[HttpHeaders.Authorization])
            when (request.url.encodedPath) {
                "/notifications" -> {
                    assertEquals("100", request.url.parameters["limit"])
                    assertEquals("0", request.url.parameters["offset"])
                    respond("""
                        [{"id":"alert-1","kind":"risk","evaluated_at":"$evaluated"},
                         {"id":"report-1","kind":"report","evaluated_at":"$evaluated"}]
                    """.trimIndent())
                }
                "/notifications/risk/alert-1" -> respond(riskJson)
                "/notifications/report/report-1" -> respond(reportJson)
                else -> fail("Ruta inesperada")
            }
        }))
        try {
            val (alert, report) = api.listInbox(session)
            assertEquals("2026-12-01 16:00 UTC", inboxDateTime(alert.evaluatedAt))
            val risk = assertIs<RiskNotice>(api.getInboxDetail(session, alert.target))
            assertEquals("TORNILLO-M6", risk.sku)
            assertEquals("2026-12-03", risk.firstShortage)
            assertEquals("1.125", risk.shortageQuantity)
            assertEquals("Aumentó la cantidad faltante prevista.", riskReason(risk.reasons.single()))
            val reportDetail = assertIs<ReportNotice>(api.getInboxDetail(session, report.target))
            assertEquals("2026-12-01", reportDetail.localDay)
            assertEquals("mat-1", reportDetail.activeIncidents.single().materialId)
            val recommendation = reportDetail.recommendations.single()
            assertEquals("Cantidad con los datos disponibles · 0 kg", recommendation.quantityLabel)
        } finally {
            api.close()
        }
    }

    @Test
    fun supportsEmptyPersonalInboxAndKeepsRoleRestriction() = runBlocking {
        val api = AuthApi("http://inventory.test", HttpClient(MockEngine { respond("[]") }))
        try {
            assertTrue(api.listInbox(session).isEmpty())
            assertTrue(Role.ADM.canReadInbox)
            assertTrue(Role.COM.canReadInbox)
            assertFalse(Role.ALM.canReadInbox)
            assertFalse(Role.PRO.canReadInbox)
        } finally {
            api.close()
        }
    }

    @Test
    fun handlesUnavailableNoticeForbiddenAndExpiredSession() = runBlocking {
        for ((status, message) in listOf(
            HttpStatusCode.NotFound to "El aviso no está disponible en tu bandeja.",
            HttpStatusCode.Forbidden to "Tu cuenta no tiene permiso para esta operación.",
            HttpStatusCode.Unauthorized to "Tu sesión venció. Vuelve a iniciar sesión.",
        )) {
            val api = AuthApi("http://inventory.test", HttpClient(MockEngine { respond("{}", status) }))
            try {
                val failure = assertFailsWith<AuthFailure> {
                    api.getInboxDetail(session, InboxTarget("alert-1", InboxKind.RISK))
                }
                assertEquals(message, failure.message)
                assertEquals(status == HttpStatusCode.Unauthorized, failure.sessionExpired)
            } finally {
                api.close()
            }
        }
    }

    private val riskJson = """
        {"id":"alert-1","kind":"risk","evaluated_at":"$evaluated","sku":"TORNILLO-M6","unit":"kg",
         "action":"escalate","first_shortage":"2026-12-03","shortage_quantity":"1.125",
         "reasons":["larger_shortage"],"closed_at":null}
    """.trimIndent()

    private val reportJson = """
        {"id":"report-1","kind":"report","local_day":"2026-12-01","evaluated_at":"$evaluated",
         "recommendations":[{"material_id":"mat-1","unit":"kg","status":"partial","quantity":"0",
             "purchase_deadline":null,"priority":null,"uncovered_days":0,
             "lead":{"days":3,"source":"manual","provisional":false},"warnings":["incomplete_demand"]}],
         "active_incidents":[{"incident_id":"incident-1","material_id":"mat-1"}]}
    """.trimIndent()
}
