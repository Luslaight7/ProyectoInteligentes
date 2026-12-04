package mx.inventariointeligente.shared

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.systemBarsPadding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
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
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp

@Composable
internal fun InventoryWorkspace(
    api: AuthApi,
    session: ActiveSession,
    pendingMovements: MutableMap<Pair<String, String>, PendingStockMovement>,
    pendingOrders: MutableMap<String, PendingPurchaseOrder>,
    pendingActivations: MutableMap<Pair<String, String>, PendingPurchaseActivation>,
    pendingReceipts: MutableMap<Pair<String, String>, PendingPurchaseReceipt>,
    pendingPlans: MutableMap<String, PendingProductionPlan>,
    pendingTransitions: MutableMap<Pair<String, String>, PendingProductionTransition>,
    pendingProductionChanges: MutableMap<Pair<String, String>, PendingProductionChange>,
    logoutBusy: Boolean,
    logoutError: String?,
    pushNotice: PushNoticeLink?,
    onPushNoticeHandled: () -> Unit,
    pushControls: AndroidPushControls?,
    onSessionExpired: (String) -> Unit,
    onLogout: () -> Unit,
) {
    var selectedId by remember(session) { mutableStateOf<String?>(null) }
    var balances by remember(session) { mutableStateOf<List<MaterialBalance>?>(null) }
    var error by remember(session) { mutableStateOf<String?>(null) }
    var reload by remember(session) { mutableStateOf(0) }
    var search by remember(session) { mutableStateOf("") }
    var browsingOrders by remember(session) { mutableStateOf(false) }
    var browsingReplenishment by remember(session) { mutableStateOf(false) }
    var browsingReports by remember(session) { mutableStateOf(false) }
    var browsingProduction by remember(session) { mutableStateOf(false) }
    var browsingInbox by remember(session) { mutableStateOf(false) }
    var inboxTarget by remember(session) { mutableStateOf<InboxTarget?>(null) }
    var inboxAccessError by remember(session) { mutableStateOf<String?>(null) }
    var registeringOrder by remember(session) { mutableStateOf(false) }
    var creatingMaterial by remember(session) { mutableStateOf(false) }
    val role = session.profile.role
    val userId = session.profile.id

    LaunchedEffect(session, pushNotice) {
        if (pushNotice == null) return@LaunchedEffect
        if (role.canReadInbox) {
            registeringOrder = false
            creatingMaterial = false
            browsingOrders = false
            val report = pushNotice.target.kind == InboxKind.REPORT
            browsingReplenishment = report
            browsingReports = report
            browsingProduction = false
            selectedId = null
            browsingInbox = !report
            inboxTarget = pushNotice.target
        } else {
            inboxAccessError = "La cuenta actual no tiene acceso a la bandeja de avisos."
        }
        onPushNoticeHandled()
    }

    LaunchedEffect(session, reload) {
        error = null
        balances = null
        try {
            balances = api.listBalances(session)
        } catch (failure: AuthFailure) {
            val message = failure.message.orEmpty()
            if (failure.sessionExpired) onSessionExpired(message) else error = message
        }
    }

    Surface(color = MaterialTheme.colors.background) {
        Box(Modifier.fillMaxSize().systemBarsPadding(), contentAlignment = Alignment.TopCenter) {
            Column(
                Modifier.widthIn(max = 920.dp).fillMaxSize().padding(16.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                Row(
                    Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(12.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Column(Modifier.weight(1f)) {
                        Text("Inventario Inteligente", style = MaterialTheme.typography.h6)
                        Text("${session.profile.username} · ${session.profile.role.label}",
                            style = MaterialTheme.typography.body2)
                    }
                    OutlinedButton(enabled = !logoutBusy, onClick = onLogout) {
                        Text(if (logoutBusy) "Cerrando…" else "Cerrar sesión")
                    }
                }
                ErrorMessage(logoutError)
                ErrorMessage(inboxAccessError)

                val materialId = selectedId
                if (creatingMaterial && role == Role.ADM) {
                    MaterialCreateScreen(api, session, onSessionExpired,
                        onCreated = { id ->
                            search = ""
                            creatingMaterial = false
                            selectedId = id
                            reload++
                        },
                        onBack = { creatingMaterial = false })
                } else if (registeringOrder && role.canManagePurchaseOrders) {
                    PurchaseOrderScreen(
                        api, session, balances.orEmpty().filter { it.isActive },
                        pending = pendingOrders[userId],
                        onPending = { pending ->
                            if (pending == null) pendingOrders.remove(userId)
                            else pendingOrders[userId] = pending
                        },
                        onSessionExpired = onSessionExpired,
                        onBack = { registeringOrder = false },
                    )
                } else if (browsingOrders && role.canReadPurchaseOrders) {
                    PurchaseOrdersScreen(
                        api, session, balances.orEmpty(),
                        mayRegister = balances != null || pendingOrders[userId] != null,
                        hasPendingRegistration = pendingOrders[userId] != null,
                        onRegister = { registeringOrder = true },
                        pendingActivationFor = { orderId -> pendingActivations[userId to orderId] },
                        onPendingActivation = { orderId, pending ->
                            val key = userId to orderId
                            if (pending == null) pendingActivations.remove(key)
                            else pendingActivations[key] = pending
                        },
                        pendingReceiptFor = { orderId -> pendingReceipts[userId to orderId] },
                        onPendingReceipt = { orderId, pending ->
                            val key = userId to orderId
                            if (pending == null) pendingReceipts.remove(key)
                            else pendingReceipts[key] = pending
                        },
                        onReceiptRegistered = { reload++ },
                        onSessionExpired = onSessionExpired,
                        onBack = { browsingOrders = false },
                    )
                } else if (browsingReplenishment) {
                    if (browsingReports && role.canReadInbox) {
                        InboxScreen(
                            api, session, InboxKind.REPORT, balances.orEmpty(),
                            selected = inboxTarget,
                            onSelected = { inboxTarget = it },
                            pushControls = null,
                            onSessionExpired = onSessionExpired,
                            onBack = { browsingReports = false },
                        )
                    } else {
                        ReplenishmentScreen(api, session, onSessionExpired,
                            onBack = { browsingReplenishment = false },
                            onOpenReportHistory = if (role.canReadInbox) {
                                { inboxTarget = null; browsingReports = true }
                            } else null)
                    }
                } else if (browsingInbox && role.canReadInbox) {
                    InboxScreen(
                        api, session, InboxKind.RISK, balances.orEmpty(),
                        selected = inboxTarget,
                        onSelected = { inboxTarget = it },
                        pushControls = pushControls,
                        onSessionExpired = onSessionExpired,
                        onBack = { browsingInbox = false },
                    )
                } else if (browsingProduction) {
                    ProductionPlansScreen(
                        api, session, balances.orEmpty(),
                        pending = pendingPlans[userId],
                        onPending = { pending ->
                            if (pending == null) pendingPlans.remove(userId)
                            else pendingPlans[userId] = pending
                        },
                        pendingTransitionFor = { planId -> pendingTransitions[userId to planId] },
                        onPendingTransition = { planId, pending ->
                            val key = userId to planId
                            if (pending == null) pendingTransitions.remove(key)
                            else pendingTransitions[key] = pending
                        },
                        pendingProductionChangeFor = { planId -> pendingProductionChanges[userId to planId] },
                        onPendingProductionChange = { planId, pending ->
                            val key = userId to planId
                            if (pending == null) pendingProductionChanges.remove(key)
                            else pendingProductionChanges[key] = pending
                        },
                        onSessionExpired = onSessionExpired,
                        onBack = { browsingProduction = false },
                    )
                } else if (materialId != null) {
                    val movementKey = session.profile.id to materialId
                    MaterialDetail(api, session, materialId, onSessionExpired,
                        pendingMovement = pendingMovements[movementKey],
                        onPendingMovement = { pending ->
                            if (pending == null) pendingMovements.remove(movementKey)
                            else pendingMovements[movementKey] = pending
                        },
                        onBack = { selectedId = null },
                        onBalanceLoaded = { detail ->
                            balances = balances?.map { if (it.materialId == detail.materialId) detail else it }
                        })
                } else {
                    Row(
                        Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text("Materiales", style = MaterialTheme.typography.h5)
                        OutlinedButton(enabled = balances != null || error != null, onClick = { reload++ }) {
                            Text(if (error == null) "Actualizar" else "Reintentar")
                        }
                    }
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        if (role == Role.ADM) {
                            OutlinedButton(onClick = { creatingMaterial = true }) { Text("Nuevo material") }
                        }
                        if (role.canReadPurchaseOrders) {
                            OutlinedButton(onClick = { browsingOrders = true }) { Text("Pedidos externos") }
                        }
                        OutlinedButton(onClick = { browsingProduction = true }) { Text("Producción") }
                        OutlinedButton(onClick = { browsingReplenishment = true }) { Text("Abastecimiento") }
                        if (role.canReadInbox) {
                            OutlinedButton(onClick = { browsingInbox = true }) { Text("Avisos") }
                        }
                    }
                    OutlinedTextField(
                        search, { search = it }, Modifier.fillMaxWidth(),
                        label = { Text("Buscar por código o nombre") }, singleLine = true,
                    )
                    val list = balances
                    when {
                        error != null -> ErrorMessage(error)
                        list == null -> Text("Cargando existencias…")
                        list.isEmpty() -> Text("Todavía no hay materiales registrados.")
                        else -> {
                            val query = search.trim()
                            val matches = list.filter {
                                it.sku.contains(query, ignoreCase = true) ||
                                    it.name.contains(query, ignoreCase = true)
                            }
                            if (matches.isEmpty()) Text("No hay materiales que coincidan con tu búsqueda.")
                            LazyColumn(
                                Modifier.fillMaxWidth().weight(1f),
                                verticalArrangement = Arrangement.spacedBy(8.dp),
                            ) {
                                items(matches, key = { it.materialId }) { balance ->
                                    Surface(shape = RoundedCornerShape(12.dp)) {
                                        Row(
                                            Modifier.fillMaxWidth().clickable { selectedId = balance.materialId }
                                                .padding(16.dp),
                                            horizontalArrangement = Arrangement.spacedBy(12.dp),
                                            verticalAlignment = Alignment.CenterVertically,
                                        ) {
                                            Column(Modifier.weight(1f)) {
                                                Text(balance.name, fontWeight = FontWeight.SemiBold)
                                                Text(balance.sku, style = MaterialTheme.typography.body2)
                                            }
                                            Column(horizontalAlignment = Alignment.End) {
                                                Text("${balance.quantity} ${balance.unit}", fontWeight = FontWeight.SemiBold)
                                                Text(if (balance.isActive) "Activo" else "Inactivo",
                                                    style = MaterialTheme.typography.body2)
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun MaterialDetail(
    api: AuthApi,
    session: ActiveSession,
    materialId: String,
    onSessionExpired: (String) -> Unit,
    pendingMovement: PendingStockMovement?,
    onPendingMovement: (PendingStockMovement?) -> Unit,
    onBack: () -> Unit,
    onBalanceLoaded: (MaterialBalance) -> Unit,
) {
    var balance by remember(session, materialId) { mutableStateOf<MaterialBalance?>(null) }
    var error by remember(session, materialId) { mutableStateOf<String?>(null) }
    var reload by remember(session, materialId) { mutableStateOf(0) }
    var refreshing by remember(session, materialId) { mutableStateOf(true) }

    LaunchedEffect(session, materialId, reload) {
        error = null
        refreshing = true
        try {
            val current = api.getBalance(session, materialId)
            balance = current
            onBalanceLoaded(current)
        } catch (failure: AuthFailure) {
            val message = failure.message.orEmpty()
            if (failure.sessionExpired) onSessionExpired(message) else error = message
        } finally {
            refreshing = false
        }
    }

    Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        OutlinedButton(onClick = onBack) { Text("Volver a materiales") }
        val current = balance
        ErrorMessage(error)
        when {
            current == null && error != null -> {
                OutlinedButton(onClick = { reload++ }) { Text("Reintentar") }
            }
            current == null -> Text("Cargando ficha del material…")
            else -> {
                Surface(Modifier.fillMaxWidth(), shape = RoundedCornerShape(16.dp)) {
                    Column(Modifier.padding(20.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                        Text(current.name, style = MaterialTheme.typography.h5)
                        Text("${current.sku} · ${if (current.isActive) "Activo" else "Inactivo"}")
                        Text("Existencia física", style = MaterialTheme.typography.subtitle1)
                        Text("${current.quantity} ${current.unit}", style = MaterialTheme.typography.h4)
                        Text("Versión del saldo ${current.version}", style = MaterialTheme.typography.body2)
                        OutlinedButton(enabled = !refreshing, onClick = { reload++ }) { Text("Actualizar") }
                    }
                }
                if (session.profile.role == Role.ADM || session.profile.role == Role.ALM) {
                    StockMovementSection(api, session, current, pendingMovement, onPendingMovement,
                        onSessionExpired, onRegistered = { reload++ })
                }
            }
        }
        androidx.compose.runtime.key(current?.version) {
            RecommendationSection(api, session, materialId, onSessionExpired)
        }
    }
}
