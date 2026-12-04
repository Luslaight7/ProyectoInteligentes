package mx.inventariointeligente.shared

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlin.uuid.Uuid

@Serializable
internal data class FinishedProduct(
    val id: String,
    val sku: String,
    val name: String,
    @SerialName("is_active") val isActive: Boolean,
) {
    val label: String get() = "$sku · $name"
}

@Serializable
internal data class ProductionBomVersion(
    val id: String,
    @SerialName("product_id") val productId: String,
    @SerialName("version_number") val versionNumber: Int,
    @SerialName("is_active") val isActive: Boolean,
)

@Serializable
internal data class ProductionPlanInput(
    @SerialName("product_id") val productId: String,
    val quantity: Int,
    @SerialName("planned_on") val plannedOn: String,
    val reason: String,
)

internal class PendingProductionPlan(
    val input: ProductionPlanInput,
    val key: String = Uuid.random().toString(),
)

internal class ProductionPlanRejected(message: String) : Exception(message)

internal val Role.canManageProductionPlans: Boolean get() = this == Role.ADM || this == Role.PRO
internal const val PRODUCTION_PLANNED = "Planificado"
internal const val PRODUCTION_IN_PROGRESS = "En proceso"
internal const val PRODUCTION_COMPLETED = "Completado"
internal const val PRODUCTION_CANCELLED = "Cancelado"

internal enum class ProductionTransition(
    val path: String,
    val label: String,
    val from: String,
    val to: String,
) {
    START("start", "Iniciar plan", PRODUCTION_PLANNED, PRODUCTION_IN_PROGRESS),
    COMPLETE("complete", "Completar plan", PRODUCTION_IN_PROGRESS, PRODUCTION_COMPLETED),
    CANCEL("cancel", "Cancelar plan", PRODUCTION_PLANNED, PRODUCTION_CANCELLED),
}

@Serializable
internal data class ProductionTransitionInput(val reason: String)

internal class PendingProductionTransition(
    val planId: String,
    val action: ProductionTransition,
    val input: ProductionTransitionInput,
    val key: String = Uuid.random().toString(),
)

internal fun productionTransitions(role: Role, status: String): List<ProductionTransition> =
    if (role.canManageProductionPlans) ProductionTransition.entries.filter { it.from == status } else emptyList()

internal fun productionPlanValidation(input: ProductionPlanInput): String? = when {
    input.productId.isBlank() -> "Selecciona un producto."
    input.quantity < 1 -> "Escribe una cantidad entera mayor que cero."
    !input.plannedOn.matches(isoDateFormat) -> "Escribe la fecha prevista en formato AAAA-MM-DD."
    input.reason.length !in 3..300 -> "Escribe un motivo de 3 a 300 caracteres."
    else -> null
}

@Serializable
internal data class ProductionPlan(
    val id: String,
    @SerialName("product_id") val productId: String,
    @SerialName("bom_version_id") val bomVersionId: String,
    @SerialName("bom_version_number") val bomVersionNumber: Int,
    val quantity: Int,
    @SerialName("planned_on") val plannedOn: String,
    val status: String,
    val requirements: List<PlanRequirement>,
) {
    val bomLabel: String get() = "BOM v$bomVersionNumber"
}

@Serializable
internal data class PlanRequirement(
    @SerialName("material_id") val materialId: String,
    val unit: String,
    @SerialName("quantity_per_product") val quantityPerProduct: String,
    @SerialName("required_quantity") val requiredQuantity: String,
    @SerialName("consumed_quantity") val consumedQuantity: String,
    @SerialName("pending_quantity") val pendingQuantity: String,
    @SerialName("excess_quantity") val excessQuantity: String,
)
