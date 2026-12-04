package mx.inventariointeligente.shared

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlin.uuid.Uuid

@Serializable
internal data class PurchaseReceiptInput(
    @SerialName("line_id") val lineId: String,
    val quantity: String,
    val unit: String,
    val reference: String,
    val reason: String,
)

internal class PendingPurchaseReceipt(
    val orderId: String,
    val input: PurchaseReceiptInput,
    val key: String = Uuid.random().toString(),
)

@Serializable
internal data class PurchaseReceipt(
    val id: String,
    @SerialName("line_id") val lineId: String,
    val quantity: String,
    val unit: String,
    val reference: String,
    @SerialName("idempotency_key") val key: String,
    @SerialName("movement_id") val movementId: String,
)

@Serializable
internal data class PurchaseReceiptResult(val receipt: PurchaseReceipt, val order: PurchaseOrder)

internal val PurchaseOrderLine.hasPendingReceipt: Boolean
    get() = (quantityInThousandths(pendingQuantity) ?: 0) > 0

internal fun purchaseReceiptValidation(input: PurchaseReceiptInput, line: PurchaseOrderLine): String? =
    quantityValidation(input.quantity, input.unit) ?: when {
        input.lineId != line.id || input.unit != line.unit -> "Verifica la partida y su unidad."
        input.reference.length !in 1..100 -> "Escribe una referencia de recepción de 1 a 100 caracteres."
        input.reason.length !in 3..300 -> "Escribe un motivo de 3 a 300 caracteres."
        else -> {
            val pending = quantityInThousandths(line.pendingQuantity)
            val requested = quantityInThousandths(input.quantity)
            if (pending != null && requested != null && requested > pending) {
                "La recepción supera el saldo pendiente."
            } else null
        }
    }

private fun quantityInThousandths(quantity: String): Long? {
    val whole = quantity.substringBefore('.').toLongOrNull() ?: return null
    val fraction = quantity.substringAfter('.', missingDelimiterValue = "")
    if (whole !in 0..999_999_999_999L || fraction.length > 3) return null
    val thousandths = fraction.padEnd(3, '0').toLongOrNull() ?: return null
    return whole * 1_000L + thousandths
}
