package mx.inventariointeligente.shared

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlin.uuid.Uuid

@Serializable
internal enum class ProductionChangeAction(val label: String) {
    @SerialName("modify") MODIFY("Modificar plan"),
    @SerialName("cancel") CANCEL("Cancelar plan"),
}

@Serializable
internal enum class ProductionChangeStatus(val label: String) {
    @SerialName("Pendiente") PENDING("Pendiente"),
    @SerialName("Aprobada") APPROVED("Aprobada"),
    @SerialName("Rechazada") REJECTED("Rechazada"),
}

internal enum class ProductionChangeDecision(
    val path: String, val label: String, val status: ProductionChangeStatus,
) {
    APPROVE("approve", "Aprobar", ProductionChangeStatus.APPROVED),
    REJECT("reject", "Rechazar", ProductionChangeStatus.REJECTED),
}

@Serializable
internal data class ProductionChangeProposal(
    val quantity: Int? = null,
    @SerialName("planned_on") val plannedOn: String? = null,
    @SerialName("bom_version_id") val bomVersionId: String? = null,
)

@Serializable
internal data class ProductionChangeInput(
    val action: ProductionChangeAction,
    val reason: String,
    val changes: ProductionChangeProposal? = null,
)

@Serializable
internal data class ProductionChangeReviewInput(val reason: String)

@Serializable
internal data class ProductionChange(
    val id: String,
    @SerialName("plan_id") val planId: String,
    val action: ProductionChangeAction,
    val proposed: ProductionChangeProposal,
    val reason: String,
    val status: ProductionChangeStatus,
    @SerialName("requester_id") val requesterId: String,
    @SerialName("review_reason") val reviewReason: String?,
)

internal sealed interface PendingProductionChange {
    val planId: String
    val key: String
    val reason: String

    class Request(
        override val planId: String,
        val input: ProductionChangeInput,
        override val key: String = Uuid.random().toString(),
    ) : PendingProductionChange {
        override val reason: String get() = input.reason
    }

    class Review(
        override val planId: String,
        val changeId: String,
        val decision: ProductionChangeDecision,
        val input: ProductionChangeReviewInput,
        override val key: String = Uuid.random().toString(),
    ) : PendingProductionChange {
        override val reason: String get() = input.reason
    }
}

internal fun canRequestProductionChange(role: Role, plan: ProductionPlan): Boolean =
    role.canManageProductionPlans && plan.status == PRODUCTION_IN_PROGRESS

internal fun ProductionChange.canBeReviewedBy(profile: UserProfile): Boolean =
    profile.role == Role.ADM && requesterId != profile.id && status == ProductionChangeStatus.PENDING

internal fun productionChangeValidation(input: ProductionChangeInput, plan: ProductionPlan): String? {
    if (input.reason.length !in 3..300) return "Escribe un motivo de 3 a 300 caracteres."
    if (input.action == ProductionChangeAction.CANCEL) return null
    val changes = input.changes ?: return "Indica al menos un cambio."
    return when {
        changes.quantity != null && changes.quantity < 1 -> "Escribe una cantidad entera mayor que cero."
        changes.plannedOn != null && !changes.plannedOn.matches(isoDateFormat) ->
            "Escribe la nueva fecha en formato AAAA-MM-DD."
        (changes.quantity == null || changes.quantity == plan.quantity) &&
            (changes.plannedOn == null || changes.plannedOn == plan.plannedOn) &&
            (changes.bomVersionId == null || changes.bomVersionId == plan.bomVersionId) ->
            "Indica una cantidad, fecha o BOM diferente de la actual."
        else -> null
    }
}
