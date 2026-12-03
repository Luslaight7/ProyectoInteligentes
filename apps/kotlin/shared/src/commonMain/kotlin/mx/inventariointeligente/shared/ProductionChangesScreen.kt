package mx.inventariointeligente.shared

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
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
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import kotlinx.coroutines.launch

@Composable
internal fun ProductionChangesScreen(
    api: AuthApi,
    session: ActiveSession,
    plan: ProductionPlan,
    pending: PendingProductionChange?,
    onPending: (PendingProductionChange?) -> Unit,
    onSessionExpired: (String) -> Unit,
    onPlanChanged: () -> Unit,
    onBack: () -> Unit,
) {
    var changes by remember(plan.id) { mutableStateOf<List<ProductionChange>?>(null) }
    var versions by remember(plan.productId) { mutableStateOf<List<ProductionBomVersion>?>(null) }
    var queryError by remember(plan.id) { mutableStateOf<String?>(null) }
    var bomError by remember(plan.productId) { mutableStateOf(false) }
    var reload by remember(plan.id) { mutableStateOf(0) }
    var requestAction by remember(plan.id) { mutableStateOf<ProductionChangeAction?>(null) }
    var review by remember(plan.id) { mutableStateOf<Pair<ProductionChange, ProductionChangeDecision>?>(null) }
    var busy by remember(plan.id) { mutableStateOf(false) }
    var actionError by remember(plan.id) { mutableStateOf<String?>(null) }
    var confirmation by remember(plan.id) { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()
    val role = session.profile.role

    LaunchedEffect(session, plan.id, reload) {
        queryError = null
        try {
            changes = api.listProductionChanges(session, plan.id)
        } catch (failure: AuthFailure) {
            val message = failure.message.orEmpty()
            if (failure.sessionExpired) onSessionExpired(message) else queryError = message
        }
    }
    LaunchedEffect(session, plan.productId, reload) {
        bomError = false
        try {
            versions = api.listProductionBoms(session, plan.productId)
        } catch (failure: AuthFailure) {
            if (failure.sessionExpired) onSessionExpired(failure.message.orEmpty()) else bomError = true
        }
    }

    fun submit(attempt: PendingProductionChange) {
        if (busy) return
        onPending(attempt)
        busy = true
        actionError = null
        confirmation = null
        requestAction = null
        review = null
        scope.launch {
            try {
                val result = api.submitProductionChange(session, attempt)
                onPending(null)
                confirmation = when (attempt) {
                    is PendingProductionChange.Request -> "Solicitud registrada · ${result.status.label}"
                    is PendingProductionChange.Review -> "Solicitud resuelta · ${result.status.label}"
                }
                reload++
                if (result.status == ProductionChangeStatus.APPROVED) onPlanChanged()
            } catch (failure: ProductionPlanRejected) {
                onPending(null)
                actionError = failure.message
                reload++
                onPlanChanged()
            } catch (failure: AuthFailure) {
                val message = failure.message.orEmpty()
                if (failure.sessionExpired) onSessionExpired(message) else actionError = message
            } finally {
                busy = false
            }
        }
    }

    requestAction?.let { action ->
        ProductionChangeRequestDialog(
            plan, action, versions, bomError, onDismiss = { requestAction = null },
            onSend = { input -> submit(PendingProductionChange.Request(plan.id, input)) },
        )
    }
    review?.let { (change, decision) ->
        ProductionChangeReviewDialog(decision, onDismiss = { review = null }, onSend = { reason ->
            submit(PendingProductionChange.Review(plan.id, change.id, decision, ProductionChangeReviewInput(reason)))
        })
    }

    val bomLabels = remember(versions) {
        versions.orEmpty().associate { it.id to "BOM v${it.versionNumber}" }
    }
    LazyColumn(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        item {
            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                OutlinedButton(onClick = onBack, enabled = !busy) { Text("Volver al plan") }
                Text("Solicitudes de cambio", style = MaterialTheme.typography.h5)
                Text("Plan · ${plan.status} · ${plan.quantity} unidades · ${plan.bomLabel}")
                confirmation?.let { Text(it, color = MaterialTheme.colors.primary, fontWeight = FontWeight.SemiBold) }
                ErrorMessage(actionError)
                if (pending != null) {
                    val label = when (pending) {
                        is PendingProductionChange.Request -> pending.input.action.label
                        is PendingProductionChange.Review -> pending.decision.label
                    }
                    Text("$label · ${pending.reason}")
                    Button(enabled = !busy, onClick = { submit(pending) }) {
                        Text(if (busy) "Guardando…" else "Reintentar operación")
                    }
                } else if (canRequestProductionChange(role, plan)) {
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        OutlinedButton(onClick = { requestAction = ProductionChangeAction.MODIFY }) {
                            Text("Solicitar modificación")
                        }
                        OutlinedButton(onClick = { requestAction = ProductionChangeAction.CANCEL }) {
                            Text("Solicitar cancelación")
                        }
                    }
                }
                OutlinedButton(enabled = !busy, onClick = { reload++ }) {
                    Text(if (queryError == null) "Actualizar solicitudes" else "Reintentar consulta")
                }
                ErrorMessage(queryError)
                if (changes == null && queryError == null) Text("Cargando solicitudes…")
                if (changes?.isEmpty() == true) Text("Todavía no hay solicitudes para este plan.")
            }
        }
        items(changes.orEmpty(), key = { it.id }) { change ->
            Surface(Modifier.fillMaxWidth(), shape = RoundedCornerShape(12.dp)) {
                Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    Text("${change.action.label} · ${change.status.label}", fontWeight = FontWeight.SemiBold)
                    change.proposed.quantity?.let { Text("Cantidad propuesta · $it unidades") }
                    change.proposed.plannedOn?.let { Text("Fecha propuesta · $it") }
                    change.proposed.bomVersionId?.let { Text("Versión propuesta · ${bomLabels[it] ?: it}") }
                    Text("Motivo · ${change.reason}")
                    Text(if (change.requesterId == session.profile.id) "Solicitada por tu cuenta"
                        else "Cuenta solicitante · ${change.requesterId}", style = MaterialTheme.typography.body2)
                    change.reviewReason?.let { Text("Motivo de la revisión · $it") }
                    if (!busy && pending == null && queryError == null && change.canBeReviewedBy(session.profile)) {
                        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            ProductionChangeDecision.entries.forEach { decision ->
                                OutlinedButton(onClick = { review = change to decision }) { Text(decision.label) }
                            }
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun ProductionChangeRequestDialog(
    plan: ProductionPlan,
    action: ProductionChangeAction,
    versions: List<ProductionBomVersion>?,
    bomError: Boolean,
    onDismiss: () -> Unit,
    onSend: (ProductionChangeInput) -> Unit,
) {
    var quantity by remember { mutableStateOf("") }
    var plannedOn by remember { mutableStateOf("") }
    var bomId by remember { mutableStateOf("") }
    var reason by remember { mutableStateOf("") }
    var error by remember { mutableStateOf<String?>(null) }

    Dialog(onDismissRequest = onDismiss) {
        Surface(shape = RoundedCornerShape(16.dp)) {
            Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).padding(16.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("Solicitar ${if (action == ProductionChangeAction.MODIFY) "modificación" else "cancelación"}",
                    style = MaterialTheme.typography.h6)
                if (action == ProductionChangeAction.MODIFY) {
                    OutlinedTextField(quantity, { quantity = it }, Modifier.fillMaxWidth(),
                        label = { Text("Nueva cantidad (opcional)") }, singleLine = true,
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number))
                    OutlinedTextField(plannedOn, { plannedOn = it }, Modifier.fillMaxWidth(),
                        label = { Text("Nueva fecha AAAA-MM-DD (opcional)") }, singleLine = true)
                    val alternatives = versions.orEmpty().filter { it.id != plan.bomVersionId }
                    when {
                        bomError -> Text("La consulta de versiones de BOM no está disponible.")
                        versions == null -> Text("Consultando versiones de BOM…")
                        alternatives.isNotEmpty() -> {
                            CatalogPicker("BOM", alternatives.map { CatalogOption(it.id, "BOM v${it.versionNumber}") },
                                bomId, onPicked = { bomId = it })
                            if (bomId.isNotEmpty()) {
                                OutlinedButton(onClick = { bomId = "" }) { Text("Conservar BOM del plan") }
                            }
                        }
                    }
                }
                OutlinedTextField(reason, { reason = it }, Modifier.fillMaxWidth(),
                    label = { Text("Motivo de la solicitud") }, minLines = 2)
                ErrorMessage(error)
                Button(onClick = {
                    val proposal = if (action == ProductionChangeAction.MODIFY) ProductionChangeProposal(
                        quantity.trim().takeIf { it.isNotEmpty() }?.let { it.toIntOrNull() ?: 0 },
                        plannedOn.trim().ifEmpty { null }, bomId.ifEmpty { null },
                    ) else null
                    val input = ProductionChangeInput(action, reason.trim(), proposal)
                    error = productionChangeValidation(input, plan)
                    if (error == null) onSend(input)
                }) { Text("Enviar solicitud") }
                OutlinedButton(onClick = onDismiss) { Text("Volver a solicitudes") }
            }
        }
    }
}

@Composable
private fun ProductionChangeReviewDialog(
    decision: ProductionChangeDecision,
    onDismiss: () -> Unit,
    onSend: (String) -> Unit,
) {
    var reason by remember { mutableStateOf("") }
    var error by remember { mutableStateOf<String?>(null) }
    Dialog(onDismissRequest = onDismiss) {
        Surface(shape = RoundedCornerShape(16.dp)) {
            Column(Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("${decision.label} solicitud", style = MaterialTheme.typography.h6)
                OutlinedTextField(reason, { reason = it }, Modifier.fillMaxWidth(),
                    label = { Text("Motivo de la revisión") }, minLines = 2)
                ErrorMessage(error)
                Button(onClick = {
                    val cleaned = reason.trim()
                    if (cleaned.length in 3..300) onSend(cleaned)
                    else error = "Escribe un motivo de 3 a 300 caracteres."
                }) { Text(if (decision == ProductionChangeDecision.APPROVE) "Confirmar aprobación" else "Confirmar rechazo") }
                OutlinedButton(onClick = onDismiss) { Text("Volver a solicitudes") }
            }
        }
    }
}
