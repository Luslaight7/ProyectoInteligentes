package mx.inventariointeligente.shared

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.Button
import androidx.compose.material.MaterialTheme
import androidx.compose.material.OutlinedButton
import androidx.compose.material.OutlinedTextField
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
internal fun ProductionPlanCreateScreen(
    api: AuthApi,
    session: ActiveSession,
    products: List<FinishedProduct>,
    pending: PendingProductionPlan?,
    onPending: (PendingProductionPlan?) -> Unit,
    onSessionExpired: (String) -> Unit,
    onBack: () -> Unit,
    onCreated: (ProductionPlan) -> Unit,
) {
    var productId by remember { mutableStateOf("") }
    var quantity by remember { mutableStateOf("") }
    var plannedOn by remember { mutableStateOf("") }
    var reason by remember { mutableStateOf("") }
    var bomRequest by remember { mutableStateOf(0) }
    var boms by remember(productId, bomRequest) { mutableStateOf<List<ProductionBomVersion>?>(null) }
    var bomError by remember(productId, bomRequest) { mutableStateOf<String?>(null) }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()
    val currentBom = boms?.singleOrNull { it.isActive }

    LaunchedEffect(session, productId, bomRequest) {
        if (productId.isEmpty()) return@LaunchedEffect
        try {
            boms = api.listProductionBoms(session, productId)
        } catch (failure: AuthFailure) {
            val message = failure.message.orEmpty()
            if (failure.sessionExpired) onSessionExpired(message) else bomError = message
        }
    }

    fun submit() {
        if (busy) return
        val attempt = pending ?: run {
            if (currentBom == null) return
            val input = ProductionPlanInput(productId, quantity.trim().toIntOrNull() ?: 0, plannedOn.trim(), reason.trim())
            error = productionPlanValidation(input)
            if (error != null) return
            PendingProductionPlan(input)
        }
        onPending(attempt)
        busy = true
        error = null
        scope.launch {
            try {
                val plan = api.createProductionPlan(session, attempt)
                onPending(null)
                onCreated(plan)
            } catch (failure: ProductionPlanRejected) {
                val input = attempt.input
                onPending(null)
                productId = input.productId
                quantity = input.quantity.toString()
                plannedOn = input.plannedOn
                reason = input.reason
                error = failure.message
                bomRequest++
            } catch (failure: AuthFailure) {
                val message = failure.message.orEmpty()
                if (failure.sessionExpired) onSessionExpired(message) else error = message
            } finally {
                busy = false
            }
        }
    }

    Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState()),
        verticalArrangement = Arrangement.spacedBy(12.dp)) {
        OutlinedButton(onClick = onBack) { Text("Volver a planes") }
        Text("Crear plan de producción", style = MaterialTheme.typography.h5)
        if (pending != null) {
            val input = pending.input
            val product = products.firstOrNull { it.id == input.productId }
            Text(product?.label ?: "Producto · ${input.productId}")
            Text("${input.quantity} unidades · ${input.plannedOn}")
            Text("Motivo · ${input.reason}")
            ErrorMessage(error)
            Button(enabled = !busy, onClick = ::submit) {
                Text(if (busy) "Guardando…" else "Reintentar creación")
            }
        } else {
            if (products.isEmpty()) {
                Text("El catálogo no tiene productos activos disponibles.")
            } else {
                CatalogPicker("Producto", products.map { CatalogOption(it.id, it.label) }, productId) {
                    productId = it
                    error = null
                }
            }
            if (productId.isNotEmpty()) {
                when {
                    bomError != null -> {
                        ErrorMessage(bomError)
                        OutlinedButton(onClick = { bomRequest++ }) { Text("Reintentar consulta de BOM") }
                    }
                    boms == null -> Text("Consultando la BOM vigente…")
                    currentBom != null -> Text("BOM vigente · v${currentBom.versionNumber}")
                    else -> Text("El producto necesita una BOM vigente para crear un plan.")
                }
            }
            OutlinedTextField(quantity, { quantity = it }, Modifier.fillMaxWidth(),
                label = { Text("Cantidad de productos") }, singleLine = true,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number))
            OutlinedTextField(plannedOn, { plannedOn = it }, Modifier.fillMaxWidth(),
                label = { Text("Fecha prevista (AAAA-MM-DD)") }, singleLine = true)
            OutlinedTextField(reason, { reason = it }, Modifier.fillMaxWidth(),
                label = { Text("Motivo del plan") }, minLines = 2)
            ErrorMessage(error)
            Button(
                enabled = currentBom != null && products.any { it.id == productId },
                onClick = ::submit,
            ) { Text("Guardar plan") }
        }
    }
}
