package mx.inventariointeligente.shared

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.Button
import androidx.compose.material.MaterialTheme
import androidx.compose.material.OutlinedButton
import androidx.compose.material.OutlinedTextField
import androidx.compose.material.Surface
import androidx.compose.material.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.launch

@Composable
internal fun PurchaseReceiptSection(
    api: AuthApi,
    session: ActiveSession,
    order: PurchaseOrder,
    materialsById: Map<String, MaterialBalance>,
    pending: PendingPurchaseReceipt?,
    canSubmit: Boolean,
    onPending: (PendingPurchaseReceipt?) -> Unit,
    onSessionExpired: (String) -> Unit,
    onRegistered: (PurchaseReceiptResult) -> Unit,
    onRejected: () -> Unit,
) {
    var expanded by remember(order.id) { mutableStateOf(false) }
    var lineId by remember(order.id) { mutableStateOf("") }
    var quantity by remember(order.id) { mutableStateOf("") }
    var reference by remember(order.id) { mutableStateOf("") }
    var reason by remember(order.id) { mutableStateOf("") }
    var busy by remember(order.id) { mutableStateOf(false) }
    var error by remember(order.id) { mutableStateOf<String?>(null) }
    var confirmation by remember(order.id) { mutableStateOf<PurchaseReceipt?>(null) }
    val scope = rememberCoroutineScope()
    val openLines = order.lines.filter { it.hasPendingReceipt }
    val line = openLines.firstOrNull { it.id == lineId }
    val canStart = order.acceptsReceipts && openLines.isNotEmpty()

    fun submit() {
        if (!canSubmit || busy) return
        val attempt = pending ?: run {
            val currentLine = line ?: return
            val input = PurchaseReceiptInput(currentLine.id, quantity.trim().replace(',', '.'), currentLine.unit,
                reference.trim(), reason.trim())
            error = purchaseReceiptValidation(input, currentLine)
            if (error != null) return
            PendingPurchaseReceipt(order.id, input)
        }
        onPending(attempt)
        busy = true
        error = null
        confirmation = null
        scope.launch {
            try {
                val result = api.registerPurchaseReceipt(session, attempt)
                onPending(null)
                confirmation = result.receipt
                expanded = false
                lineId = ""
                quantity = ""
                reference = ""
                reason = ""
                onRegistered(result)
            } catch (failure: PurchaseOrderRejected) {
                onPending(null)
                lineId = attempt.input.lineId
                quantity = attempt.input.quantity
                reference = attempt.input.reference
                reason = attempt.input.reason
                expanded = true
                error = failure.message
                onRejected()
            } catch (failure: AuthFailure) {
                val message = failure.message.orEmpty()
                if (failure.sessionExpired) onSessionExpired(message) else error = message
            } finally {
                busy = false
            }
        }
    }

    if (!canStart && pending == null && confirmation == null && error == null) return
    Surface(Modifier.fillMaxWidth(), shape = RoundedCornerShape(12.dp)) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text("Recepción física", style = MaterialTheme.typography.h6)
            confirmation?.let {
                Text("Recepción registrada · ${it.quantity} ${it.unit} · ${it.reference}",
                    color = MaterialTheme.colors.primary)
            }
            ErrorMessage(error)
            when {
                pending != null -> {
                    Text("${pending.input.quantity} ${pending.input.unit} · ${pending.input.reference}")
                    Text("Motivo · ${pending.input.reason}")
                    Button(enabled = canSubmit && !busy, onClick = ::submit) {
                        Text(if (busy) "Registrando…" else "Reintentar recepción")
                    }
                }
                expanded && canStart -> {
                    CatalogPicker("Partida", openLines.map { openLine ->
                        val index = order.lines.indexOf(openLine) + 1
                        CatalogOption(openLine.id, "$index. ${materialsById[openLine.materialId]?.sku ?: openLine.materialId}" +
                            " · ${openLine.pendingQuantity} ${openLine.unit} pendientes")
                    }, lineId, onPicked = {
                        lineId = it
                        error = null
                    })
                    OutlinedTextField(quantity, { quantity = it }, Modifier.fillMaxWidth(),
                        label = { Text(line?.let { "Cantidad recibida (${it.unit})" } ?: "Cantidad recibida") },
                        singleLine = true, keyboardOptions = KeyboardOptions(
                            keyboardType = if (line?.unit == "pza") KeyboardType.Number else KeyboardType.Decimal,
                        ))
                    OutlinedTextField(reference, { reference = it }, Modifier.fillMaxWidth(),
                        label = { Text("Referencia de recepción") }, singleLine = true)
                    OutlinedTextField(reason, { reason = it }, Modifier.fillMaxWidth(),
                        label = { Text("Motivo de la recepción") }, minLines = 2)
                    Button(enabled = canSubmit && line != null, onClick = ::submit) { Text("Confirmar recepción") }
                    OutlinedButton(onClick = {
                        expanded = false
                        error = null
                    }) { Text("Cerrar formulario") }
                }
                canStart -> OutlinedButton(enabled = canSubmit, onClick = {
                    lineId = openLines.singleOrNull()?.id.orEmpty()
                    expanded = true
                }) { Text("Registrar recepción") }
            }
        }
    }
}

@Composable
internal fun PurchaseReceiptHistory(
    api: AuthApi,
    session: ActiveSession,
    order: PurchaseOrder,
    materialsById: Map<String, MaterialBalance>,
    latestReceiptId: String?,
    onSessionExpired: (String) -> Unit,
) {
    var expanded by remember(order.id) { mutableStateOf(false) }
    var reload by remember(order.id) { mutableStateOf(0) }
    var entries by remember(order.id) { mutableStateOf<List<PurchaseReceipt>?>(null) }
    var error by remember(order.id) { mutableStateOf<String?>(null) }

    LaunchedEffect(session, order.id, expanded, latestReceiptId, reload) {
        if (!expanded) return@LaunchedEffect
        entries = null
        error = null
        try {
            entries = api.listPurchaseReceipts(session, order.id)
        } catch (failure: AuthFailure) {
            val message = failure.message.orEmpty()
            if (failure.sessionExpired) onSessionExpired(message) else error = message
        }
    }

    OutlinedButton(onClick = { expanded = !expanded }) {
        Text(if (expanded) "Ocultar recepciones" else "Consultar recepciones")
    }
    if (expanded) {
        val receipts = entries
        when {
            error != null -> {
                ErrorMessage(error)
                OutlinedButton(onClick = { reload++ }) { Text("Reintentar consulta de recepciones") }
            }
            receipts == null -> Text("Cargando recepciones…")
            receipts.isEmpty() -> Text("Todavía no hay recepciones registradas.")
            else -> {
                Text("Recepciones registradas", style = MaterialTheme.typography.h6)
                val linesById = order.lines.associateBy { it.id }
                receipts.forEach { receipt ->
                    val sku = linesById[receipt.lineId]?.let { materialsById[it.materialId]?.sku }
                    val material = sku?.let { "$it · " }.orEmpty()
                    Text("$material${receipt.quantity} ${receipt.unit} · ${receipt.reference}")
                }
                OutlinedButton(onClick = { reload++ }) { Text("Actualizar recepciones") }
            }
        }
    }
}
