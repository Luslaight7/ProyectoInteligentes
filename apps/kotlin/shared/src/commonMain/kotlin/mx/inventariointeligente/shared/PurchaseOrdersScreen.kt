package mx.inventariointeligente.shared

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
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
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.launch

@Composable
internal fun PurchaseOrdersScreen(
    api: AuthApi,
    session: ActiveSession,
    materials: List<MaterialBalance>,
    mayRegister: Boolean,
    hasPendingRegistration: Boolean,
    onRegister: () -> Unit,
    pendingActivationFor: (String) -> PendingPurchaseActivation?,
    onPendingActivation: (String, PendingPurchaseActivation?) -> Unit,
    pendingReceiptFor: (String) -> PendingPurchaseReceipt?,
    onPendingReceipt: (String, PendingPurchaseReceipt?) -> Unit,
    onReceiptRegistered: () -> Unit,
    onSessionExpired: (String) -> Unit,
    onBack: () -> Unit,
) {
    var orders by remember(session) { mutableStateOf<List<PurchaseOrder>?>(null) }
    var error by remember(session) { mutableStateOf<String?>(null) }
    var reload by remember(session) { mutableStateOf(0) }
    var search by remember(session) { mutableStateOf("") }
    var selectedId by remember(session) { mutableStateOf<String?>(null) }
    val orderId = selectedId

    LaunchedEffect(session, reload) {
        orders = null
        error = null
        try {
            orders = api.listPurchaseOrders(session)
        } catch (failure: AuthFailure) {
            val message = failure.message.orEmpty()
            if (failure.sessionExpired) onSessionExpired(message) else error = message
        }
    }

    if (orderId != null) {
        PurchaseOrderDetail(
            api, session, orderId, materials,
            pending = pendingActivationFor(orderId),
            onPending = { onPendingActivation(orderId, it) },
            pendingReceipt = pendingReceiptFor(orderId),
            onPendingReceipt = { onPendingReceipt(orderId, it) },
            onReceiptRegistered = onReceiptRegistered,
            onSessionExpired = onSessionExpired,
            onBack = {
                selectedId = null
                reload++
            },
        )
        return
    }

    Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        OutlinedButton(onClick = onBack) { Text("Volver a materiales") }
        Row(
            Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text("Pedidos externos", style = MaterialTheme.typography.h5)
            OutlinedButton(enabled = orders != null || error != null, onClick = { reload++ }) {
                Text(if (error == null) "Actualizar" else "Reintentar")
            }
        }
        if (session.profile.role.canManagePurchaseOrders) {
            OutlinedButton(enabled = mayRegister, onClick = onRegister) {
                Text(if (hasPendingRegistration) "Revisar pedido por confirmar" else "Registrar pedido externo")
            }
        }
        val list = orders
        when {
            error != null -> ErrorMessage(error)
            list == null -> Text("Cargando pedidos…")
            list.isEmpty() -> Text("Todavía no hay pedidos externos registrados.")
            else -> {
                OutlinedTextField(search, { search = it }, Modifier.fillMaxWidth(),
                    label = { Text("Buscar por referencia o proveedor") }, singleLine = true)
                val query = search.trim()
                val matches = list.filter {
                    it.reference.contains(query, ignoreCase = true) || it.supplierName.contains(query, ignoreCase = true)
                }
                if (matches.isEmpty()) {
                    Text("No hay pedidos que coincidan con tu búsqueda.")
                    return@Column
                }
                LazyColumn(
                    Modifier.fillMaxWidth().weight(1f),
                    verticalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    items(matches, key = { it.id }) { order ->
                        Surface(shape = RoundedCornerShape(12.dp)) {
                            Column(Modifier.fillMaxWidth().clickable { selectedId = order.id }.padding(12.dp)) {
                                Text(order.reference, fontWeight = FontWeight.SemiBold)
                                Text(order.supplierName)
                                Text("${order.status} · ${order.orderedOn}", style = MaterialTheme.typography.body2)
                            }
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun PurchaseOrderDetail(
    api: AuthApi,
    session: ActiveSession,
    orderId: String,
    materials: List<MaterialBalance>,
    pending: PendingPurchaseActivation?,
    onPending: (PendingPurchaseActivation?) -> Unit,
    pendingReceipt: PendingPurchaseReceipt?,
    onPendingReceipt: (PendingPurchaseReceipt?) -> Unit,
    onReceiptRegistered: () -> Unit,
    onSessionExpired: (String) -> Unit,
    onBack: () -> Unit,
) {
    var order by remember(orderId) { mutableStateOf<PurchaseOrder?>(null) }
    var queryError by remember(orderId) { mutableStateOf<String?>(null) }
    var reload by remember(orderId) { mutableStateOf(0) }
    var refreshing by remember(orderId) { mutableStateOf(true) }
    var expanded by remember(orderId) { mutableStateOf(false) }
    var reason by remember(orderId) { mutableStateOf("") }
    var activating by remember(orderId) { mutableStateOf(false) }
    var activationError by remember(orderId) { mutableStateOf<String?>(null) }
    var activated by remember(orderId) { mutableStateOf(false) }
    var latestReceiptId by remember(orderId) { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()
    val materialsById = remember(materials) { materials.associateBy { it.materialId } }
    val canReceive = session.profile.role.canReceivePurchaseOrders

    LaunchedEffect(session, orderId, reload) {
        refreshing = true
        queryError = null
        try {
            order = api.getPurchaseOrder(session, orderId)
        } catch (failure: AuthFailure) {
            val message = failure.message.orEmpty()
            if (failure.sessionExpired) onSessionExpired(message) else queryError = message
        } finally {
            refreshing = false
        }
    }

    fun activate() {
        if (activating || refreshing) return
        val input = pending?.input ?: PurchaseActivationInput(reason.trim())
        if (input.reason.length !in 3..300) {
            activationError = "Escribe un motivo de 3 a 300 caracteres."
            return
        }
        val attempt = pending ?: PendingPurchaseActivation(orderId, input)
        onPending(attempt)
        activating = true
        activationError = null
        scope.launch {
            try {
                order = api.activatePurchaseOrder(session, attempt)
                onPending(null)
                expanded = false
                activated = true
                reload++
            } catch (failure: PurchaseOrderRejected) {
                onPending(null)
                reason = input.reason
                expanded = true
                activationError = failure.message
                reload++
            } catch (failure: AuthFailure) {
                val message = failure.message.orEmpty()
                if (failure.sessionExpired) onSessionExpired(message) else activationError = message
            } finally {
                activating = false
            }
        }
    }

    Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState()),
        verticalArrangement = Arrangement.spacedBy(12.dp)) {
        OutlinedButton(onClick = onBack) { Text("Volver a pedidos") }
        val current = order
        ErrorMessage(queryError)
        if (current == null && refreshing) Text("Cargando pedido…")
        if (current != null || queryError != null) {
            OutlinedButton(enabled = !refreshing && !activating && (pendingReceipt == null || !canReceive), onClick = {
                refreshing = true
                reload++
            }) {
                Text(if (queryError == null) "Actualizar pedido" else "Reintentar consulta")
            }
        }

        if (current != null) {
            Text(current.reference, style = MaterialTheme.typography.h5)
            Text("Estado · ${current.status}", fontWeight = FontWeight.SemiBold)
            Text("Proveedor · ${current.supplierName}")
            Text("Fecha del pedido · ${current.orderedOn}")
        }
        if (activated) Text("Pedido activado. Las existencias se actualizan con la recepción física.",
            color = MaterialTheme.colors.primary)
        ErrorMessage(activationError)
        if (session.profile.role.canManagePurchaseOrders) {
            when {
                pending != null -> {
                    Text("Motivo · ${pending.input.reason}")
                    Button(enabled = !activating && !refreshing, onClick = ::activate) {
                        Text(if (activating) "Activando…" else "Reintentar activación")
                    }
                }
                current?.status == PURCHASE_REGISTERED && queryError == null -> {
                    if (expanded) {
                        OutlinedTextField(reason, { reason = it }, Modifier.fillMaxWidth(),
                            label = { Text("Motivo de la activación") }, minLines = 2)
                        Button(enabled = !refreshing, onClick = ::activate) { Text("Confirmar activación") }
                        OutlinedButton(onClick = {
                            expanded = false
                            activationError = null
                        }) { Text("Cerrar formulario") }
                    } else {
                        OutlinedButton(enabled = !refreshing, onClick = { expanded = true }) {
                            Text("Activar pedido")
                        }
                    }
                }
            }
        }
        if (current != null) {
            if (canReceive) {
                PurchaseReceiptSection(
                    api, session, current, materialsById, pendingReceipt,
                    canSubmit = !refreshing && !activating && pending == null &&
                        (queryError == null || pendingReceipt != null),
                    onPending = onPendingReceipt,
                    onSessionExpired = onSessionExpired,
                    onRegistered = { result ->
                        order = result.order
                        latestReceiptId = result.receipt.id
                        refreshing = true
                        reload++
                        onReceiptRegistered()
                    },
                    onRejected = {
                        refreshing = true
                        reload++
                    },
                )
            }
            Text("Partidas", style = MaterialTheme.typography.h6)
            current.lines.forEach { line ->
                Surface(Modifier.fillMaxWidth(), shape = RoundedCornerShape(12.dp)) {
                    Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        Text(materialsById[line.materialId]?.sku ?: line.materialId, fontWeight = FontWeight.SemiBold)
                        Text("Pedidas · ${line.quantity} ${line.unit}")
                        Text("Recibidas · ${line.receivedQuantity} ${line.unit}")
                        Text("Pendientes · ${line.pendingQuantity} ${line.unit}")
                        Text("Canceladas · ${line.cancelledQuantity} ${line.unit}")
                        Text("Fecha prevista · ${line.expectedOn ?: "Sin fecha"}", style = MaterialTheme.typography.body2)
                    }
                }
            }
            PurchaseReceiptHistory(api, session, current, materialsById, latestReceiptId, onSessionExpired)
        }
    }
}
