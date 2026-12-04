package mx.inventariointeligente.shared

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.selection.SelectionContainer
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
import androidx.compose.ui.window.Dialog
import kotlinx.coroutines.launch

@Composable
internal fun ProductionPlansScreen(
    api: AuthApi,
    session: ActiveSession,
    materials: List<MaterialBalance>,
    pending: PendingProductionPlan?,
    onPending: (PendingProductionPlan?) -> Unit,
    pendingTransitionFor: (String) -> PendingProductionTransition?,
    onPendingTransition: (String, PendingProductionTransition?) -> Unit,
    pendingProductionChangeFor: (String) -> PendingProductionChange?,
    onPendingProductionChange: (String, PendingProductionChange?) -> Unit,
    onSessionExpired: (String) -> Unit,
    onBack: () -> Unit,
) {
    var plans by remember(session) { mutableStateOf<List<ProductionPlan>?>(null) }
    var products by remember(session) { mutableStateOf(emptyMap<String, FinishedProduct>()) }
    var planError by remember(session) { mutableStateOf<String?>(null) }
    var productError by remember(session) { mutableStateOf<String?>(null) }
    var reload by remember(session) { mutableStateOf(0) }
    var query by remember(session) { mutableStateOf("") }
    var selectedId by remember(session) { mutableStateOf<String?>(null) }
    var creating by remember(session) { mutableStateOf(false) }
    var createdId by remember(session) { mutableStateOf<String?>(null) }

    LaunchedEffect(session, reload) {
        planError = null
        plans = null
        try {
            plans = api.listProductionPlans(session)
        } catch (failure: AuthFailure) {
            val message = failure.message.orEmpty()
            if (failure.sessionExpired) onSessionExpired(message) else planError = message
        }
    }
    LaunchedEffect(session, reload) {
        productError = null
        try {
            products = api.listFinishedProducts(session).associateBy { it.id }
        } catch (failure: AuthFailure) {
            val message = failure.message.orEmpty()
            if (failure.sessionExpired) onSessionExpired(message) else productError = message
        }
    }

    val planId = selectedId
    if (creating && session.profile.role.canManageProductionPlans) {
        ProductionPlanCreateScreen(
            api, session, products.values.filter { it.isActive }, pending, onPending,
            onSessionExpired = onSessionExpired,
            onBack = { creating = false },
            onCreated = { plan ->
                creating = false
                createdId = plan.id
                selectedId = plan.id
            },
        )
        return
    }
    if (planId != null) {
        ProductionPlanDetail(
            api, session, planId, products, materials, createdId == planId,
            pendingTransition = pendingTransitionFor(planId),
            onPendingTransition = { onPendingTransition(planId, it) },
            pendingProductionChange = pendingProductionChangeFor(planId),
            onPendingProductionChange = { onPendingProductionChange(planId, it) },
            onSessionExpired = onSessionExpired,
            onBack = {
                selectedId = null
                createdId = null
                reload++
            },
        )
        return
    }

    Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        OutlinedButton(onClick = onBack) { Text("Volver a materiales") }
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically) {
            Text("Planes de producción", style = MaterialTheme.typography.h6)
            OutlinedButton(enabled = plans != null || planError != null, onClick = { reload++ }) {
                Text(if (planError == null) "Actualizar" else "Reintentar")
            }
        }
        if (session.profile.role.canManageProductionPlans) {
            OutlinedButton(enabled = products.values.any { it.isActive } || pending != null,
                onClick = { creating = true }) {
                Text(if (pending == null) "Crear plan" else "Revisar plan por confirmar")
            }
        }
        OutlinedTextField(query, { query = it }, Modifier.fillMaxWidth(),
            label = { Text("Buscar por producto, estado o ID del plan") }, singleLine = true)
        if (productError != null) {
            ErrorMessage("No se pudo consultar el catálogo de productos. Vuelve a cargar la lista para intentarlo otra vez.")
        }
        val list = plans
        when {
            planError != null -> ErrorMessage(planError)
            list == null -> Text("Cargando planes…")
            list.isEmpty() -> Text("Todavía no hay planes de producción.")
            else -> {
                val search = query.trim()
                val matches = list.filter { plan ->
                    val product = products[plan.productId]
                    plan.id.contains(search, ignoreCase = true) ||
                        plan.status.contains(search, ignoreCase = true) ||
                        product?.label?.contains(search, ignoreCase = true) == true
                }
                if (matches.isEmpty()) Text("No hay planes que coincidan con tu búsqueda.")
                LazyColumn(Modifier.fillMaxWidth().weight(1f), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    items(matches, key = { it.id }) { plan ->
                        Surface(shape = RoundedCornerShape(12.dp)) {
                            Column(Modifier.fillMaxWidth().clickable { selectedId = plan.id }.padding(14.dp)) {
                                Text(products[plan.productId]?.label ?: "Producto · ${plan.productId}",
                                    fontWeight = FontWeight.SemiBold)
                                Text("${plan.status} · ${plan.plannedOn}")
                                Text("${plan.quantity} unidades · ${plan.bomLabel}", style = MaterialTheme.typography.body2)
                            }
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun ProductionPlanDetail(
    api: AuthApi,
    session: ActiveSession,
    planId: String,
    products: Map<String, FinishedProduct>,
    materials: List<MaterialBalance>,
    created: Boolean,
    pendingTransition: PendingProductionTransition?,
    onPendingTransition: (PendingProductionTransition?) -> Unit,
    pendingProductionChange: PendingProductionChange?,
    onPendingProductionChange: (PendingProductionChange?) -> Unit,
    onSessionExpired: (String) -> Unit,
    onBack: () -> Unit,
) {
    var plan by remember(planId) { mutableStateOf<ProductionPlan?>(null) }
    var error by remember(planId) { mutableStateOf<String?>(null) }
    var reload by remember(planId) { mutableStateOf(0) }
    var refreshing by remember(planId) { mutableStateOf(true) }
    var selectedAction by remember(planId) { mutableStateOf<ProductionTransition?>(null) }
    var reason by remember(planId) { mutableStateOf("") }
    var transitioning by remember(planId) { mutableStateOf(false) }
    var actionError by remember(planId) { mutableStateOf<String?>(null) }
    var actionMessage by remember(planId) { mutableStateOf<String?>(null) }
    var showingChanges by remember(planId) { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    val materialsById = remember(materials) { materials.associateBy { it.materialId } }

    LaunchedEffect(session, planId, reload) {
        refreshing = true
        error = null
        try {
            plan = api.getProductionPlan(session, planId)
        } catch (failure: AuthFailure) {
            val message = failure.message.orEmpty()
            if (failure.sessionExpired) onSessionExpired(message) else error = message
        } finally {
            refreshing = false
        }
    }

    fun refresh() {
        refreshing = true
        reload++
    }

    fun transition(action: ProductionTransition) {
        if (transitioning || refreshing) return
        val request = pendingTransition ?: run {
            if (plan?.status != action.from) return
            val input = ProductionTransitionInput(reason.trim())
            if (input.reason.length !in 3..300) {
                actionError = "Escribe un motivo de 3 a 300 caracteres."
                return
            }
            PendingProductionTransition(planId, action, input)
        }
        onPendingTransition(request)
        transitioning = true
        actionError = null
        actionMessage = null
        scope.launch {
            try {
                plan = api.transitionProductionPlan(session, request)
                onPendingTransition(null)
                actionMessage = "Cambio confirmado · ${request.action.to}"
                selectedAction = null
                reason = ""
                refresh()
            } catch (failure: ProductionPlanRejected) {
                onPendingTransition(null)
                actionError = failure.message
                selectedAction = null
                refresh()
            } catch (failure: AuthFailure) {
                val message = failure.message.orEmpty()
                if (failure.sessionExpired) onSessionExpired(message) else actionError = message
            } finally {
                transitioning = false
            }
        }
    }

    val action = selectedAction
    if (action != null) {
        ProductionTransitionDialog(
            action, reason, pendingTransition, transitioning, actionError,
            onReasonChange = { reason = it },
            onConfirm = { transition(action) },
            onDismiss = { if (!transitioning) selectedAction = null },
        )
    }

    val current = plan
    if (showingChanges && current != null) {
        ProductionChangesScreen(
            api, session, current, pendingProductionChange, onPendingProductionChange,
            onSessionExpired = onSessionExpired, onPlanChanged = ::refresh,
            onBack = {
                showingChanges = false
                refresh()
            },
        )
        return
    }

    LazyColumn(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        item {
            OutlinedButton(onClick = onBack) { Text("Volver a planes") }
        }
        if (created) {
            item { Text("Plan creado", color = MaterialTheme.colors.primary, fontWeight = FontWeight.SemiBold) }
        }
        actionMessage?.let { message ->
            item { Text(message, color = MaterialTheme.colors.primary, fontWeight = FontWeight.SemiBold) }
        }
        item {
            Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                ErrorMessage(error)
                ErrorMessage(actionError)
                if (current == null && refreshing) Text("Cargando el plan…")
                if (current != null) {
                    Text(products[current.productId]?.label ?: "Producto · ${current.productId}",
                        style = MaterialTheme.typography.h5)
                    Text("Estado · ${current.status}")
                    Text("Fecha prevista · ${current.plannedOn}")
                    Text("Cantidad planificada · ${current.quantity} unidades")
                    Text("Lista de materiales del plan · ${current.bomLabel}", fontWeight = FontWeight.SemiBold)
                    SelectionContainer {
                        Text("ID del plan · ${current.id}", style = MaterialTheme.typography.body2)
                    }
                }
                if (current != null || error != null) {
                    OutlinedButton(enabled = !refreshing && !transitioning, onClick = ::refresh) {
                        Text(if (error == null) "Actualizar plan" else "Reintentar consulta")
                    }
                }
                val pending = pendingTransition
                if (pending != null && session.profile.role.canManageProductionPlans) {
                    OutlinedButton(enabled = !refreshing, onClick = { selectedAction = pending.action }) {
                        Text("Reintentar cambio de estado")
                    }
                } else if (current != null && error == null) {
                    val actions = productionTransitions(session.profile.role, current.status)
                    if (actions.isNotEmpty()) {
                        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            actions.forEach { candidate ->
                                OutlinedButton(enabled = !refreshing, onClick = {
                                    reason = ""
                                    actionError = null
                                    selectedAction = candidate
                                }) { Text(candidate.label) }
                            }
                        }
                    }
                }
                if (current != null) {
                    OutlinedButton(onClick = { showingChanges = true }) { Text("Solicitudes de cambio") }
                    Text("Materiales del plan", style = MaterialTheme.typography.h6)
                    if (current.requirements.isEmpty()) Text("Este plan no tiene materiales asociados.")
                }
            }
        }
        if (current != null) {
            items(current.requirements, key = { "${it.materialId}:${it.unit}" }) { requirement ->
                val material = materialsById[requirement.materialId]
                val label = material?.let { "${it.sku} · ${it.name}" } ?: "Material · ${requirement.materialId}"
                Surface(Modifier.fillMaxWidth(), shape = RoundedCornerShape(12.dp)) {
                    Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        Text(label, fontWeight = FontWeight.SemiBold)
                        Text("Por producto · ${requirement.quantityPerProduct} ${requirement.unit}")
                        Text("Requerido · ${requirement.requiredQuantity} ${requirement.unit}")
                        Text("Consumido · ${requirement.consumedQuantity} ${requirement.unit}")
                        Text("Pendiente · ${requirement.pendingQuantity} ${requirement.unit}")
                        Text("Consumo excedente · ${requirement.excessQuantity} ${requirement.unit}")
                    }
                }
            }
        }
    }
}

@Composable
private fun ProductionTransitionDialog(
    action: ProductionTransition,
    reason: String,
    pending: PendingProductionTransition?,
    transitioning: Boolean,
    error: String?,
    onReasonChange: (String) -> Unit,
    onConfirm: () -> Unit,
    onDismiss: () -> Unit,
) {
    Dialog(onDismissRequest = onDismiss) {
        Surface(shape = RoundedCornerShape(16.dp)) {
            Column(Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(action.label, style = MaterialTheme.typography.h6)
                Text("${action.from} → ${action.to}")
                if (pending == null) {
                    OutlinedTextField(reason, onReasonChange, Modifier.fillMaxWidth(),
                        label = { Text("Motivo del cambio") }, minLines = 2)
                } else {
                    Text("Motivo · ${pending.input.reason}")
                }
                ErrorMessage(error)
                Button(enabled = !transitioning, onClick = onConfirm) {
                    Text(when {
                        transitioning -> "Guardando…"
                        pending != null -> "Reintentar cambio"
                        action == ProductionTransition.CANCEL -> "Confirmar cancelación"
                        else -> "Confirmar cambio"
                    })
                }
                OutlinedButton(enabled = !transitioning, onClick = onDismiss) { Text("Volver al plan") }
            }
        }
    }
}
