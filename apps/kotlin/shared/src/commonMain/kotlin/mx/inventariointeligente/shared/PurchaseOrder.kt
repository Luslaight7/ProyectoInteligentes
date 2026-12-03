package mx.inventariointeligente.shared

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlin.uuid.Uuid

@Serializable
internal data class Supplier(val id: String, val code: String, val name: String)

@Serializable
internal data class PurchaseOrderInput(
    @SerialName("external_reference") val reference: String,
    @SerialName("supplier_id") val supplierId: String,
    @SerialName("ordered_on") val orderedOn: String,
    val lines: List<PurchaseLineInput>,
    val reason: String,
)

@Serializable
internal data class PurchaseLineInput(
    @SerialName("material_id") val materialId: String,
    val unit: String,
    @SerialName("ordered_quantity") val quantity: String,
    @SerialName("expected_on") val expectedOn: String?,
)

@Serializable
internal data class PurchaseOrder(
    val id: String,
    @SerialName("external_reference") val reference: String,
    @SerialName("supplier_id") val supplierId: String,
    @SerialName("supplier_name") val supplierName: String,
    @SerialName("ordered_on") val orderedOn: String,
    val status: String,
    val lines: List<PurchaseOrderLine>,
)

@Serializable
internal data class PurchaseOrderLine(
    val id: String,
    @SerialName("material_id") val materialId: String,
    val unit: String,
    @SerialName("ordered_quantity") val quantity: String,
    @SerialName("received_quantity") val receivedQuantity: String,
    @SerialName("cancelled_quantity") val cancelledQuantity: String,
    @SerialName("pending_quantity") val pendingQuantity: String,
    @SerialName("expected_on") val expectedOn: String?,
)

internal class PendingPurchaseOrder(val input: PurchaseOrderInput, val key: String = Uuid.random().toString())

@Serializable
internal data class PurchaseActivationInput(val reason: String)

internal class PendingPurchaseActivation(
    val orderId: String,
    val input: PurchaseActivationInput,
    val key: String = Uuid.random().toString(),
)

internal class PurchaseOrderRejected(message: String) : Exception(message)

internal val Role.canManagePurchaseOrders: Boolean get() = this == Role.ADM || this == Role.COM
internal val Role.canReadPurchaseOrders: Boolean get() = canManagePurchaseOrders || this == Role.ALM
internal val Role.canReceivePurchaseOrders: Boolean get() = this == Role.ADM || this == Role.ALM
internal const val PURCHASE_REGISTERED = "Registrado"
internal const val PURCHASE_PENDING = "Pendiente"
internal const val PURCHASE_PARTIALLY_RECEIVED = "Parcialmente recibido"

internal val PurchaseOrder.acceptsReceipts: Boolean
    get() = status == PURCHASE_PENDING || status == PURCHASE_PARTIALLY_RECEIVED

internal const val PURCHASE_LINE_LIMIT = 100
internal val isoDateFormat = Regex("[0-9]{4}-[0-9]{2}-[0-9]{2}")

internal fun purchaseLineValidation(line: PurchaseLineInput): String? =
    quantityValidation(line.quantity, line.unit) ?: when {
        line.expectedOn != null && !line.expectedOn.matches(isoDateFormat) ->
            "Escribe la fecha prevista en formato AAAA-MM-DD o déjala vacía."
        else -> null
    }

internal fun purchaseOrderValidation(order: PurchaseOrderInput): String? = when {
    order.reference.length !in 1..100 -> "Escribe una referencia externa de 1 a 100 caracteres."
    order.supplierId.isEmpty() -> "Selecciona el proveedor elegido para el pedido."
    !order.orderedOn.matches(isoDateFormat) -> "Escribe la fecha del pedido en formato AAAA-MM-DD."
    order.reason.length !in 3..300 -> "Escribe un motivo de 3 a 300 caracteres."
    order.lines.size !in 1..PURCHASE_LINE_LIMIT -> "Agrega entre 1 y $PURCHASE_LINE_LIMIT partidas."
    order.lines.any { it.expectedOn != null && it.expectedOn < order.orderedOn } ->
        "La fecha prevista de una partida es anterior a la fecha del pedido."
    else -> order.lines.firstNotNullOfOrNull(::purchaseLineValidation)
}
