package mx.inventariointeligente.shared

import io.ktor.client.HttpClient
import io.ktor.client.plugins.HttpTimeout
import io.ktor.client.request.bearerAuth
import io.ktor.client.request.delete
import io.ktor.client.request.get
import io.ktor.client.request.header
import io.ktor.client.request.parameter
import io.ktor.client.request.post
import io.ktor.client.request.put
import io.ktor.client.request.setBody
import io.ktor.client.statement.HttpResponse
import io.ktor.client.statement.bodyAsText
import io.ktor.http.ContentType
import io.ktor.http.HttpStatusCode
import io.ktor.http.appendPathSegments
import io.ktor.http.contentType
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import kotlin.coroutines.cancellation.CancellationException

@Serializable
enum class Role(val label: String) {
    ADM("Administración"),
    COM("Compras"),
    ALM("Almacén"),
    PRO("Producción"),
}

@Serializable
data class UserProfile(val id: String, val username: String, val role: Role)

class ActiveSession internal constructor(
    val profile: UserProfile,
    val expiresInSeconds: Int,
    internal val accessToken: String,
)

class AuthFailure(message: String, val sessionExpired: Boolean = false) : Exception(message)

@Serializable
internal data class MaterialBalance(
    @SerialName("material_id") val materialId: String,
    val sku: String,
    val name: String,
    val unit: String,
    @SerialName("is_active") val isActive: Boolean,
    val quantity: String,
    val version: Long,
)

@Serializable
private class LoginRequest(val username: String, val password: String)

@Serializable
private class LoginResponse(
    @SerialName("access_token") val accessToken: String,
    @SerialName("expires_in") val expiresIn: Int,
)

class AuthApi(
    baseUrl: String,
    private val client: HttpClient = inventoryHttpClient(),
) {
    private val root = baseUrl.trimEnd('/')
    private val json = Json { ignoreUnknownKeys = true }

    suspend fun checkHealth(): Unit = translateErrors {
        val response = client.get("$root/health")
        accepted(response)
        val health = json.decodeFromString<ServerHealth>(response.bodyAsText())
        if (health.status != "ok" || health.database != "ok") {
            throw AuthFailure("El servidor todavía no está listo. Intenta de nuevo.")
        }
    }

    suspend fun login(username: String, password: String): ActiveSession = translateErrors {
        val response = client.post("$root/auth/login") {
            contentType(ContentType.Application.Json)
            setBody(json.encodeToString(LoginRequest(username, password)))
        }
        accepted(response)
        val credentials = json.decodeFromString<LoginResponse>(response.bodyAsText())
        if (credentials.accessToken.isBlank() || credentials.expiresIn !in 1..86_400) {
            throw AuthFailure("El servidor devolvió una sesión inválida.")
        }
        val profile = client.get("$root/auth/me") { bearerAuth(credentials.accessToken) }
        accepted(profile)
        ActiveSession(json.decodeFromString<UserProfile>(profile.bodyAsText()),
            credentials.expiresIn, credentials.accessToken)
    }

    suspend fun logout(session: ActiveSession): Unit = translateErrors {
        val response = client.post("$root/auth/logout") { bearerAuth(session.accessToken) }
        if (response.status != HttpStatusCode.Unauthorized) accepted(response)
    }

    internal suspend fun listBalances(session: ActiveSession): List<MaterialBalance> = translateErrors {
        readPages<MaterialBalance>(session, "inventory/balances").distinctBy { it.materialId }
    }

    internal suspend fun createMaterial(session: ActiveSession, input: MaterialCreateInput): String = translateErrors {
        val response = client.post("$root/materials") {
            bearerAuth(session.accessToken)
            contentType(ContentType.Application.Json)
            setBody(json.encodeToString(input))
        }
        when (response.status) {
            HttpStatusCode.Conflict ->
                throw AuthFailure("Ya existe un material con ese número de parte. Puedes buscarlo en Materiales.")
            HttpStatusCode.UnprocessableEntity ->
                throw AuthFailure("Revisa el número de parte, el nombre y la unidad.")
            else -> accepted(response, authenticatedQuery = true)
        }
        json.decodeFromString<CreatedMaterial>(response.bodyAsText()).id
    }

    internal suspend fun listActiveSuppliers(session: ActiveSession): List<Supplier> = translateErrors {
        readPages<Supplier>(session, "suppliers", activeOnly = true).distinctBy { it.id }
    }

    internal suspend fun listPurchaseOrders(session: ActiveSession): List<PurchaseOrder> = translateErrors {
        readPages<PurchaseOrder>(session, "purchase-orders").distinctBy { it.id }
    }

    internal suspend fun listFinishedProducts(session: ActiveSession): List<FinishedProduct> = translateErrors {
        readPages<FinishedProduct>(session, "products").distinctBy { it.id }
    }

    internal suspend fun listProductionPlans(session: ActiveSession): List<ProductionPlan> = translateErrors {
        readPages<ProductionPlan>(session, "production-plans").distinctBy { it.id }
    }

    internal suspend fun listInbox(session: ActiveSession): List<InboxNotice> = translateErrors {
        readPages<InboxNotice>(session, "notifications").distinctBy { it.kind to it.id }
    }

    internal suspend fun getInboxDetail(session: ActiveSession, notice: InboxTarget): InboxDetail = translateErrors {
        val response = client.get("$root/notifications") {
            url { appendPathSegments(notice.kind.path, notice.id, encodeSlash = true) }
            bearerAuth(session.accessToken)
        }
        if (response.status == HttpStatusCode.NotFound) {
            throw AuthFailure("El aviso no está disponible en tu bandeja.")
        }
        accepted(response, authenticatedQuery = true)
        val body = response.bodyAsText()
        val detail = when (notice.kind) {
            InboxKind.RISK -> json.decodeFromString<RiskNotice>(body)
            InboxKind.RISK_GROUP -> json.decodeFromString<RiskGroupNotice>(body)
            InboxKind.REPORT -> json.decodeFromString<ReportNotice>(body)
        }
        if (detail.id != notice.id || detail.kind != notice.kind) {
            throw AuthFailure("El servidor devolvió un aviso inesperado.")
        }
        detail
    }

    suspend fun registerAndroidPush(session: ActiveSession, token: String): String = translateErrors {
        val response = client.put("$root/notifications/devices") {
            bearerAuth(session.accessToken)
            contentType(ContentType.Application.Json)
            setBody(json.encodeToString(AndroidDeviceRegistration(token)))
        }
        if (response.status == HttpStatusCode.Conflict) {
            throw AuthFailure("El dispositivo está vinculado a otra cuenta. Cierra la sesión de esa cuenta para cambiar el vínculo.")
        }
        accepted(response, authenticatedQuery = true)
        json.decodeFromString<AndroidDevice>(response.bodyAsText()).id
    }

    suspend fun revokeAndroidPush(session: ActiveSession, deviceId: String): Unit = translateErrors {
        val response = client.delete("$root/notifications/devices") {
            url { appendPathSegments(deviceId, encodeSlash = true) }
            bearerAuth(session.accessToken)
        }
        if (response.status != HttpStatusCode.NotFound) accepted(response, authenticatedQuery = true)
    }

    internal suspend fun listProductionBoms(
        session: ActiveSession, productId: String,
    ): List<ProductionBomVersion> = translateErrors {
        val response = client.get("$root/products") {
            url { appendPathSegments(productId, "bom-versions", encodeSlash = true) }
            bearerAuth(session.accessToken)
        }
        accepted(response, authenticatedQuery = true)
        val versions = json.decodeFromString<List<ProductionBomVersion>>(response.bodyAsText())
        if (versions.any { it.productId != productId }) {
            throw AuthFailure("El servidor devolvió una versión de BOM inesperada.")
        }
        versions
    }

    internal suspend fun getProductionPlan(session: ActiveSession, planId: String): ProductionPlan = translateErrors {
        val response = client.get("$root/production-plans") {
            url { appendPathSegments(planId, encodeSlash = true) }
            bearerAuth(session.accessToken)
        }
        accepted(response, authenticatedQuery = true)
        val plan = json.decodeFromString<ProductionPlan>(response.bodyAsText())
        if (plan.id != planId) throw AuthFailure("El servidor devolvió un plan inesperado.")
        plan
    }

    internal suspend fun createProductionPlan(
        session: ActiveSession, pending: PendingProductionPlan,
    ): ProductionPlan = translateErrors {
        val response = client.post("$root/production-plans") {
            bearerAuth(session.accessToken)
            header("Idempotency-Key", pending.key)
            contentType(ContentType.Application.Json)
            setBody(json.encodeToString(pending.input))
        }
        when (response.status) {
            HttpStatusCode.NotFound -> throw ProductionPlanRejected("El producto ya no está disponible.")
            HttpStatusCode.Conflict -> {
                val body = response.bodyAsText()
                val detail = runCatching { json.decodeFromString<ApiErrorDetail>(body).detail }.getOrNull()
                val message = when (detail) {
                    "El producto está inactivo" -> "El producto está inactivo."
                    "El producto necesita una BOM vigente" -> "El producto necesita una BOM vigente."
                    else -> "El servidor detectó un conflicto al crear el plan. Revisa los datos."
                }
                throw ProductionPlanRejected(message)
            }
            HttpStatusCode.UnprocessableEntity ->
                throw ProductionPlanRejected("Revisa la fecha, la cantidad y el motivo.")
        }
        accepted(response, authenticatedQuery = true)
        val plan = json.decodeFromString<ProductionPlan>(response.bodyAsText())
        if (plan.productId != pending.input.productId || plan.quantity != pending.input.quantity ||
            plan.plannedOn != pending.input.plannedOn || plan.status != PRODUCTION_PLANNED
        ) {
            throw AuthFailure("El servidor devolvió un plan inesperado.")
        }
        plan
    }

    internal suspend fun transitionProductionPlan(
        session: ActiveSession, pending: PendingProductionTransition,
    ): ProductionPlan = translateErrors {
        val response = client.post("$root/production-plans") {
            url { appendPathSegments(pending.planId, "transitions", pending.action.path, encodeSlash = true) }
            bearerAuth(session.accessToken)
            header("Idempotency-Key", pending.key)
            contentType(ContentType.Application.Json)
            setBody(json.encodeToString(pending.input))
        }
        when (response.status) {
            HttpStatusCode.NotFound -> throw ProductionPlanRejected("El plan ya no está disponible.")
            HttpStatusCode.Conflict -> throw ProductionPlanRejected("La acción no corresponde al estado actual del plan.")
            HttpStatusCode.UnprocessableEntity -> throw ProductionPlanRejected("Revisa el motivo del cambio de estado.")
        }
        accepted(response, authenticatedQuery = true)
        val plan = json.decodeFromString<ProductionPlan>(response.bodyAsText())
        if (plan.id != pending.planId || plan.status != pending.action.to) {
            throw AuthFailure("El servidor devolvió un cambio de estado inesperado.")
        }
        plan
    }

    internal suspend fun listProductionChanges(session: ActiveSession, planId: String): List<ProductionChange> =
        translateErrors {
            val changes = readPages<ProductionChange>(session, "production-plans",
                subpath = listOf(planId, "change-requests"))
            if (changes.any { it.planId != planId }) {
                throw AuthFailure("El servidor devolvió una solicitud de otro plan.")
            }
            changes.distinctBy { it.id }
        }

    internal suspend fun submitProductionChange(
        session: ActiveSession, pending: PendingProductionChange,
    ): ProductionChange = translateErrors {
        val path = listOf(pending.planId, "change-requests")
        val response = client.post("$root/production-plans") {
            val segments = when (pending) {
                is PendingProductionChange.Request -> path
                is PendingProductionChange.Review -> path + listOf(pending.changeId, pending.decision.path)
            }
            url { appendPathSegments(segments, encodeSlash = true) }
            bearerAuth(session.accessToken)
            header("Idempotency-Key", pending.key)
            contentType(ContentType.Application.Json)
            setBody(when (pending) {
                is PendingProductionChange.Request -> json.encodeToString(pending.input)
                is PendingProductionChange.Review -> json.encodeToString(pending.input)
            })
        }
        when (response.status) {
            HttpStatusCode.NotFound -> throw ProductionPlanRejected("El plan o la solicitud ya no están disponibles.")
            HttpStatusCode.Forbidden, HttpStatusCode.Conflict, HttpStatusCode.UnprocessableEntity -> {
                val body = response.bodyAsText()
                val detail = runCatching { json.decodeFromString<ApiErrorDetail>(body).detail }.getOrNull()
                val message = when (detail) {
                    "Otra persona administradora debe resolver la solicitud" ->
                        "Otra persona administradora debe resolver la solicitud."
                    "El plan cambió desde la solicitud. Revisa el estado y presenta una solicitud nueva." ->
                        "El plan cambió desde la solicitud. Sigue pendiente y requiere una propuesta actualizada."
                    "La solicitud ya fue resuelta" -> "La solicitud ya fue resuelta."
                    "Solo se pueden solicitar cambios de planes En proceso" ->
                        "Solo se pueden solicitar cambios de planes En proceso."
                    "La propuesta coincide con el plan actual" -> "La propuesta coincide con el plan actual."
                    "Selecciona una BOM sellada del mismo producto" -> "Selecciona una BOM del mismo producto."
                    else -> "El servidor rechazó la operación. Revisa el estado y los datos de la solicitud."
                }
                throw ProductionPlanRejected(message)
            }
        }
        accepted(response, authenticatedQuery = true)
        val change = json.decodeFromString<ProductionChange>(response.bodyAsText())
        val matches = when (pending) {
            is PendingProductionChange.Request ->
                change.status == ProductionChangeStatus.PENDING && change.action == pending.input.action &&
                    change.requesterId == session.profile.id && change.proposed == (pending.input.changes ?: ProductionChangeProposal())
            is PendingProductionChange.Review -> change.id == pending.changeId && change.status == pending.decision.status
        }
        if (change.planId != pending.planId || !matches) {
            throw AuthFailure("El servidor devolvió una solicitud inesperada.")
        }
        change
    }

    internal suspend fun getPurchaseOrder(session: ActiveSession, orderId: String): PurchaseOrder = translateErrors {
        val response = client.get("$root/purchase-orders") {
            url { appendPathSegments(orderId, encodeSlash = true) }
            bearerAuth(session.accessToken)
        }
        accepted(response, authenticatedQuery = true)
        json.decodeFromString<PurchaseOrder>(response.bodyAsText()).also { checkOrderId(it, orderId) }
    }

    internal suspend fun listPurchaseReceipts(session: ActiveSession, orderId: String): List<PurchaseReceipt> =
        translateErrors {
            readPages<PurchaseReceipt>(session, "purchase-orders", subpath = listOf(orderId, "receipts"))
                .distinctBy { it.id }
        }

    private suspend inline fun <reified T> readPages(
        session: ActiveSession, path: String, activeOnly: Boolean? = null,
        subpath: List<String> = emptyList(),
    ): List<T> {
        val pageSize = 100
        val rows = mutableListOf<T>()
        var offset = 0
        do {
            val response = client.get("$root/$path") {
                if (subpath.isNotEmpty()) url { appendPathSegments(subpath, encodeSlash = true) }
                bearerAuth(session.accessToken)
                parameter("limit", pageSize)
                parameter("offset", offset)
                parameter("is_active", activeOnly)
            }
            accepted(response, authenticatedQuery = true)
            val page = json.decodeFromString<List<T>>(response.bodyAsText())
            rows.addAll(page)
            offset += page.size
        } while (page.size == pageSize)
        return rows
    }

    internal suspend fun getBalance(session: ActiveSession, materialId: String): MaterialBalance = translateErrors {
        val response = client.get("$root/inventory/balances") {
            url { appendPathSegments(materialId, encodeSlash = true) }
            bearerAuth(session.accessToken)
        }
        accepted(response, authenticatedQuery = true)
        json.decodeFromString<MaterialBalance>(response.bodyAsText())
    }

    internal suspend fun listRecommendations(session: ActiveSession, materialId: String? = null): RecommendationSnapshot =
        translateErrors {
            val response = client.get("$root/replenishment/recommendations") {
                bearerAuth(session.accessToken)
                if (materialId != null) parameter("material_id", materialId)
                parameter("horizon", RECOMMENDATION_HORIZON_DAYS)
                parameter("forecast_source", "operational")
            }
            if (response.status == HttpStatusCode.NotFound) {
                throw AuthFailure("El servidor no encontró una recomendación para este material.")
            }
            accepted(response, authenticatedQuery = true)
            json.decodeFromString<RecommendationSnapshot>(response.bodyAsText())
        }

    internal suspend fun getRecommendation(session: ActiveSession, materialId: String): RecommendationResult {
        val snapshot = listRecommendations(session, materialId)
        val recommendation = snapshot.recommendations.singleOrNull()
        if (recommendation == null || recommendation.materialId != materialId) {
            throw AuthFailure("El servidor devolvió una recomendación inesperada.")
        }
        return RecommendationResult(snapshot.localDay, recommendation)
    }

    internal suspend fun registerMovement(session: ActiveSession, pending: PendingStockMovement): RegisteredStockMovement =
        translateErrors {
            val response = client.post("$root/inventory/movements") {
                bearerAuth(session.accessToken)
                header("Idempotency-Key", pending.key)
                contentType(ContentType.Application.Json)
                setBody(json.encodeToString(pending.input))
            }
            when (response.status) {
                HttpStatusCode.NotFound -> throw StockMovementRejected("El servidor no encontró el material.")
                HttpStatusCode.UnprocessableEntity ->
                    throw StockMovementRejected("Revisa la cantidad, la unidad, la referencia y el motivo.")
                HttpStatusCode.Conflict -> {
                    val detail = runCatching {
                        json.decodeFromString<ApiErrorDetail>(response.bodyAsText()).detail
                    }.getOrNull()
                    when (detail) {
                        "Existencias insuficientes; no se registró la salida" ->
                            throw StockMovementRejected("Existencias insuficientes. El saldo no cambió.")
                        "Material inactivo; no admite movimientos nuevos" ->
                            throw StockMovementRejected("El material está inactivo.")
                        "El saldo excedería la capacidad numérica del sistema" ->
                            throw StockMovementRejected("La entrada excedería el saldo máximo permitido.")
                    }
                }
            }
            accepted(response, authenticatedQuery = true)
            val movement = json.decodeFromString<RegisteredStockMovement>(response.bodyAsText())
            if (movement.key != pending.key || movement.materialId != pending.input.materialId) {
                throw AuthFailure("El servidor devolvió un movimiento inesperado.")
            }
            movement
        }

    internal suspend fun registerPurchaseOrder(session: ActiveSession, pending: PendingPurchaseOrder): PurchaseOrder =
        translateErrors {
            val response = client.post("$root/purchase-orders") {
                bearerAuth(session.accessToken)
                header("Idempotency-Key", pending.key)
                contentType(ContentType.Application.Json)
                setBody(json.encodeToString(pending.input))
            }
            when (response.status) {
                HttpStatusCode.NotFound ->
                    throw PurchaseOrderRejected("El proveedor o un material ya no está disponible.")
                HttpStatusCode.UnprocessableEntity ->
                    throw PurchaseOrderRejected("El servidor rechazó los datos. Revisa las fechas y las cantidades.")
                HttpStatusCode.Conflict ->
                    throw PurchaseOrderRejected("Revisa si la referencia ya existe o si el proveedor o un material está inactivo.")
            }
            accepted(response, authenticatedQuery = true)
            val order = json.decodeFromString<PurchaseOrder>(response.bodyAsText())
            if (order.reference != pending.input.reference || order.supplierId != pending.input.supplierId) {
                throw AuthFailure("El servidor devolvió un pedido inesperado.")
            }
            order
        }

    internal suspend fun activatePurchaseOrder(session: ActiveSession, pending: PendingPurchaseActivation): PurchaseOrder =
        translateErrors {
            val response = client.post("$root/purchase-orders") {
                url { appendPathSegments(pending.orderId, "activate", encodeSlash = true) }
                bearerAuth(session.accessToken)
                header("Idempotency-Key", pending.key)
                contentType(ContentType.Application.Json)
                setBody(json.encodeToString(pending.input))
            }
            when (response.status) {
                HttpStatusCode.NotFound -> throw PurchaseOrderRejected("El pedido ya no está disponible.")
                HttpStatusCode.Conflict -> throw PurchaseOrderRejected("Actualiza el pedido. Su estado o la activación ya cambió.")
                HttpStatusCode.UnprocessableEntity -> throw PurchaseOrderRejected("Revisa el motivo de la activación.")
            }
            accepted(response, authenticatedQuery = true)
            val order = json.decodeFromString<PurchaseOrder>(response.bodyAsText())
            checkOrderId(order, pending.orderId)
            if (order.status != PURCHASE_PENDING) {
                throw AuthFailure("El servidor devolvió un estado de activación inesperado.")
            }
            order
        }

    internal suspend fun registerPurchaseReceipt(
        session: ActiveSession, pending: PendingPurchaseReceipt,
    ): PurchaseReceiptResult = translateErrors {
        val response = client.post("$root/purchase-orders") {
            url { appendPathSegments(pending.orderId, "receipts", encodeSlash = true) }
            bearerAuth(session.accessToken)
            header("Idempotency-Key", pending.key)
            contentType(ContentType.Application.Json)
            setBody(json.encodeToString(pending.input))
        }
        when (response.status) {
            HttpStatusCode.NotFound -> throw PurchaseOrderRejected("El pedido o la partida ya no están disponibles.")
            HttpStatusCode.UnprocessableEntity ->
                throw PurchaseOrderRejected("Revisa la cantidad, la unidad, la referencia y el motivo.")
            HttpStatusCode.Conflict -> {
                val body = response.bodyAsText()
                val detail = runCatching { json.decodeFromString<ApiErrorDetail>(body).detail }.getOrNull()
                val message = when (detail) {
                    "La recepción supera el saldo pendiente" -> "La recepción supera el saldo pendiente."
                    "Material inactivo; revisar antes de recibir" -> "El material está inactivo."
                    "El saldo excedería la capacidad numérica del sistema" ->
                        "La recepción excedería el saldo máximo permitido."
                    else -> "El pedido o la partida cambiaron. Actualiza el detalle antes de continuar."
                }
                throw PurchaseOrderRejected(message)
            }
        }
        accepted(response, authenticatedQuery = true)
        val result = json.decodeFromString<PurchaseReceiptResult>(response.bodyAsText())
        checkOrderId(result.order, pending.orderId)
        if (result.receipt.key != pending.key || result.receipt.lineId != pending.input.lineId) {
            throw AuthFailure("El servidor devolvió una recepción inesperada.")
        }
        result
    }

    private fun checkOrderId(order: PurchaseOrder, expectedId: String) {
        if (order.id != expectedId) throw AuthFailure("El servidor devolvió un pedido inesperado.")
    }

    fun close() = client.close()

    private fun accepted(response: HttpResponse, authenticatedQuery: Boolean = false) {
        when (response.status.value) {
            in 200..299 -> return
            401 -> if (authenticatedQuery) {
                throw AuthFailure("Tu sesión venció. Vuelve a iniciar sesión.", sessionExpired = true)
            } else {
                throw AuthFailure("El usuario o la contraseña son incorrectos, o la sesión venció.")
            }
            403 -> throw AuthFailure("Tu cuenta no tiene permiso para esta operación.")
            404 -> throw AuthFailure("El servidor no encontró el recurso solicitado.")
            422 -> throw AuthFailure(if (authenticatedQuery) "El servidor rechazó la consulta."
                else "Revisa el formato del usuario y la contraseña.")
            in 500..599 -> throw AuthFailure("El servicio no está disponible. Intenta de nuevo.")
            else -> throw AuthFailure("El servidor no pudo completar la operación.")
        }
    }

    private suspend fun <T> translateErrors(action: suspend () -> T): T {
        try {
            return action()
        } catch (error: CancellationException) {
            throw error
        } catch (error: AuthFailure) {
            throw error
        } catch (error: StockMovementRejected) {
            throw error
        } catch (error: PurchaseOrderRejected) {
            throw error
        } catch (error: ProductionPlanRejected) {
            throw error
        } catch (_: IllegalArgumentException) {
            throw AuthFailure("El servidor devolvió datos que la aplicación no reconoce.")
        } catch (_: Exception) {
            throw AuthFailure("No se pudo conectar. Revisa la dirección, la red y el certificado del servidor.")
        }
    }
}

internal fun io.ktor.client.HttpClientConfig<*>.inventoryTimeouts() {
    followRedirects = false
    install(HttpTimeout) {
        requestTimeoutMillis = 8_000
        connectTimeoutMillis = 5_000
    }
}

internal expect fun inventoryHttpClient(): HttpClient

@Serializable
private class ServerHealth(val status: String, val database: String)

@Serializable
private class ApiErrorDetail(val detail: String)
