package mx.inventariointeligente.shared

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlin.uuid.Uuid

@Serializable
internal enum class StockMovementKind(val label: String) {
    @SerialName("entrada") ENTRY("Entrada"),
    @SerialName("salida") EXIT("Salida"),
}

@Serializable
internal data class StockMovementInput(
    @SerialName("material_id") val materialId: String,
    val kind: StockMovementKind,
    val quantity: String,
    val unit: String,
    val reference: String,
    val reason: String,
)

internal class PendingStockMovement(val input: StockMovementInput, val key: String = Uuid.random().toString())

@Serializable
internal data class RegisteredStockMovement(
    val id: String,
    @SerialName("material_id") val materialId: String,
    @SerialName("idempotency_key") val key: String,
    @SerialName("balance_after") val balanceAfter: String,
)

internal class StockMovementRejected(message: String) : Exception(message)

private val exactQuantity = Regex("[0-9]{1,12}(?:\\.[0-9]{1,3})?")

internal fun quantityValidation(quantity: String, unit: String): String? = when {
    !quantity.matches(exactQuantity) || quantity.none { it in '1'..'9' } ->
        "Escribe una cantidad mayor que cero con un máximo de tres decimales."
    unit == "pza" && '.' in quantity -> "Escribe un número entero de piezas."
    else -> null
}

internal fun movementValidation(input: StockMovementInput): String? = quantityValidation(input.quantity, input.unit) ?: when {
    input.reference.isEmpty() || input.reference.length > 100 -> "Escribe una referencia de 1 a 100 caracteres."
    input.reason.length !in 3..300 -> "Escribe un motivo de 3 a 300 caracteres."
    else -> null
}
