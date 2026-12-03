package mx.inventariointeligente.shared

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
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
internal fun PurchaseOrderScreen(
    api: AuthApi,
    session: ActiveSession,
    materials: List<MaterialBalance>,
    pending: PendingPurchaseOrder?,
    onPending: (PendingPurchaseOrder?) -> Unit,
    onSessionExpired: (String) -> Unit,
    onBack: () -> Unit,
) {
    var suppliers by remember { mutableStateOf<List<Supplier>?>(null) }
    var supplierError by remember { mutableStateOf<String?>(null) }
    var fetchSuppliers by remember { mutableStateOf(0) }
    var reference by remember { mutableStateOf("") }
    var supplierId by remember { mutableStateOf("") }
    var orderedOn by remember { mutableStateOf("") }
    var reason by remember { mutableStateOf("") }
    var lines by remember { mutableStateOf(emptyList<PurchaseLineInput>()) }
    var editingLine by remember { mutableStateOf(false) }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    var registered by remember { mutableStateOf<PurchaseOrder?>(null) }
    val scope = rememberCoroutineScope()

    LaunchedEffect(session, fetchSuppliers) {
        supplierError = null
        try {
            suppliers = api.listActiveSuppliers(session)
        } catch (failure: AuthFailure) {
            val message = failure.message.orEmpty()
            if (failure.sessionExpired) onSessionExpired(message) else supplierError = message
        }
    }

    fun submit() {
        if (busy || editingLine) return
        val input = pending?.input ?: PurchaseOrderInput(
            reference.trim(), supplierId, orderedOn.trim(), lines, reason.trim(),
        )
        if (pending == null) {
            error = purchaseOrderValidation(input)
            if (error != null) return
        }
        val attempt = pending ?: PendingPurchaseOrder(input)
        onPending(attempt)
        busy = true
        error = null
        scope.launch {
            try {
                registered = api.registerPurchaseOrder(session, attempt)
                onPending(null)
            } catch (failure: PurchaseOrderRejected) {
                onPending(null)
                reference = input.reference
                supplierId = input.supplierId
                orderedOn = input.orderedOn
                reason = input.reason
                lines = input.lines
                error = failure.message
            } catch (failure: AuthFailure) {
                val message = failure.message.orEmpty()
                if (failure.sessionExpired) onSessionExpired(message) else error = message
            } finally {
                busy = false
            }
        }
    }

    val materialsById = remember(materials) { materials.associateBy { it.materialId } }
    val availableSuppliers = suppliers.orEmpty()
    val order = registered
    Column(
        Modifier.fillMaxWidth().verticalScroll(rememberScrollState()),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        OutlinedButton(onClick = onBack) { Text("Volver a pedidos") }
        Text("Registrar pedido externo", style = MaterialTheme.typography.h5)
        when {
            order != null -> {
                Text("${order.reference} · ${order.status}", fontWeight = FontWeight.SemiBold)
                Text("Proveedor · ${order.supplierName}")
                Text("Fecha del pedido · ${order.orderedOn}")
                Text("El pedido se guardó sin cambiar las existencias.")
                order.lines.forEach { line ->
                    val label = materialsById[line.materialId]?.sku ?: line.materialId
                    Text("$label · ${line.quantity} ${line.unit} · Pendiente ${line.pendingQuantity} ${line.unit}")
                }
            }
            pending != null -> {
                val input = pending.input
                val supplier = availableSuppliers.firstOrNull { it.id == input.supplierId }
                Text("${input.reference} · ${supplier?.name ?: input.supplierId} · ${input.orderedOn}")
                Text("Motivo · ${input.reason}")
                input.lines.forEach { line -> PurchaseLineSummary(line, materialsById[line.materialId]) }
                if (!busy) Text("Confirma el resultado reintentando el mismo pedido.")
                ErrorMessage(error)
                Button(enabled = !busy, onClick = ::submit) {
                    Text(if (busy) "Registrando…" else "Reintentar registro")
                }
            }
            else -> {
                OutlinedTextField(reference, { reference = it }, Modifier.fillMaxWidth(),
                    label = { Text("Referencia externa") }, singleLine = true)
                when {
                    supplierError != null -> {
                        ErrorMessage(supplierError)
                        OutlinedButton(onClick = { fetchSuppliers++ }) { Text("Reintentar consulta de proveedores") }
                    }
                    suppliers == null -> Text("Cargando proveedores…")
                    availableSuppliers.isEmpty() -> Text("El catálogo no tiene proveedores activos.")
                    else -> CatalogPicker("Proveedor",
                        availableSuppliers.map { CatalogOption(it.id, "${it.code} · ${it.name}") },
                        supplierId, onPicked = { supplierId = it })
                }
                OutlinedTextField(orderedOn, { orderedOn = it }, Modifier.fillMaxWidth(),
                    label = { Text("Fecha del pedido (AAAA-MM-DD)") }, singleLine = true)
                OutlinedTextField(reason, { reason = it }, Modifier.fillMaxWidth(),
                    label = { Text("Motivo del registro") }, minLines = 2)
                Text("Partidas", style = MaterialTheme.typography.h6)
                lines.forEachIndexed { index, line ->
                    Surface(Modifier.fillMaxWidth(), shape = RoundedCornerShape(12.dp)) {
                        Column(Modifier.padding(12.dp)) {
                            PurchaseLineSummary(line, materialsById[line.materialId])
                            OutlinedButton(onClick = {
                                lines = lines.filterIndexed { position, _ -> position != index }
                            }) { Text("Quitar partida") }
                        }
                    }
                }
                when {
                    editingLine -> PurchaseLineEditor(materials, onCancel = { editingLine = false }) { line ->
                        lines = lines + line
                        editingLine = false
                        error = null
                    }
                    materials.isEmpty() -> Text("El catálogo no tiene materiales activos disponibles.")
                    lines.size < PURCHASE_LINE_LIMIT -> OutlinedButton(onClick = { editingLine = true }) {
                        Text("Agregar partida")
                    }
                }
                ErrorMessage(error)
                Button(enabled = !editingLine && availableSuppliers.any { it.id == supplierId },
                    onClick = ::submit) { Text("Registrar pedido") }
            }
        }
    }
}

@Composable
private fun PurchaseLineSummary(line: PurchaseLineInput, material: MaterialBalance?) {
    Text("${material?.sku ?: line.materialId} · ${line.quantity} ${line.unit}")
    line.expectedOn?.let { Text("Fecha prevista · $it", style = MaterialTheme.typography.body2) }
}

@Composable
private fun PurchaseLineEditor(
    materials: List<MaterialBalance>,
    onCancel: () -> Unit,
    onAdd: (PurchaseLineInput) -> Unit,
) {
    var materialId by remember { mutableStateOf("") }
    var quantity by remember { mutableStateOf("") }
    var expectedOn by remember { mutableStateOf("") }
    var error by remember { mutableStateOf<String?>(null) }
    val material = materials.firstOrNull { it.materialId == materialId }
    Surface(Modifier.fillMaxWidth(), shape = RoundedCornerShape(12.dp)) {
        Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            CatalogPicker("Material", materials.map { CatalogOption(it.materialId, "${it.sku} · ${it.name}") },
                materialId, onPicked = { materialId = it })
            OutlinedTextField(quantity, { quantity = it }, Modifier.fillMaxWidth(),
                label = { Text(material?.let { "Cantidad (${it.unit})" } ?: "Cantidad") }, singleLine = true,
                keyboardOptions = KeyboardOptions(
                    keyboardType = if (material?.unit == "pza") KeyboardType.Number else KeyboardType.Decimal,
                ))
            OutlinedTextField(expectedOn, { expectedOn = it }, Modifier.fillMaxWidth(),
                label = { Text("Fecha prevista opcional (AAAA-MM-DD)") }, singleLine = true)
            ErrorMessage(error)
            Button(enabled = material != null, onClick = {
                val selected = material ?: return@Button
                val line = PurchaseLineInput(selected.materialId, selected.unit, quantity.trim().replace(',', '.'),
                    expectedOn.trim().ifEmpty { null })
                error = purchaseLineValidation(line)
                if (error == null) onAdd(line)
            }) { Text("Guardar partida") }
            OutlinedButton(onClick = onCancel) { Text("Cancelar partida") }
        }
    }
}

internal data class CatalogOption(val id: String, val label: String)

@Composable
internal fun CatalogPicker(title: String, options: List<CatalogOption>, selected: String, onPicked: (String) -> Unit) {
    var open by remember { mutableStateOf(false) }
    val choice = options.firstOrNull { it.id == selected }
    OutlinedButton(modifier = Modifier.fillMaxWidth(), onClick = { open = true }) {
        Text(choice?.label ?: "Seleccionar ${title.lowercase()}")
    }
    if (open) {
        var query by remember { mutableStateOf("") }
        val matches = options.filter { it.label.contains(query.trim(), ignoreCase = true) }
        Dialog(onDismissRequest = { open = false }) {
            Surface(shape = RoundedCornerShape(16.dp)) {
                Column(Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text(title, style = MaterialTheme.typography.h6)
                    OutlinedTextField(query, { query = it }, Modifier.fillMaxWidth(),
                        label = { Text("Buscar por código o nombre") }, singleLine = true)
                    if (matches.isEmpty()) Text("Sin coincidencias.")
                    LazyColumn(Modifier.fillMaxWidth().heightIn(max = 240.dp)) {
                        items(matches, key = { it.id }) { option ->
                            Text(option.label, Modifier.fillMaxWidth().clickable {
                                onPicked(option.id)
                                open = false
                            }.padding(vertical = 12.dp))
                        }
                    }
                    OutlinedButton(onClick = { open = false }) { Text("Cerrar") }
                }
            }
        }
    }
}
