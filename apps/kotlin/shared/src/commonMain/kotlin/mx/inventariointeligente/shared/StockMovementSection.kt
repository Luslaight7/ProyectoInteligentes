package mx.inventariointeligente.shared

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.Button
import androidx.compose.material.MaterialTheme
import androidx.compose.material.OutlinedButton
import androidx.compose.material.OutlinedTextField
import androidx.compose.material.RadioButton
import androidx.compose.material.Surface
import androidx.compose.material.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.launch

@Composable
internal fun StockMovementSection(
    api: AuthApi,
    session: ActiveSession,
    material: MaterialBalance,
    pending: PendingStockMovement?,
    onPending: (PendingStockMovement?) -> Unit,
    onSessionExpired: (String) -> Unit,
    onRegistered: () -> Unit,
) {
    var expanded by remember(material.materialId) { mutableStateOf(false) }
    var kind by remember(material.materialId) { mutableStateOf(StockMovementKind.ENTRY) }
    var quantity by remember(material.materialId) { mutableStateOf("") }
    var reference by remember(material.materialId) { mutableStateOf("") }
    var reason by remember(material.materialId) { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    var confirmation by remember { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()

    fun submit() {
        if (busy) return
        val input = pending?.input ?: StockMovementInput(
            material.materialId, kind, quantity.trim().replace(',', '.'), material.unit, reference.trim(), reason.trim(),
        )
        if (pending == null) {
            error = movementValidation(input)
            if (error != null) return
        }
        val attempt = pending ?: PendingStockMovement(input)
        onPending(attempt)
        busy = true
        error = null
        confirmation = null
        scope.launch {
            try {
                val result = api.registerMovement(session, attempt)
                onPending(null)
                confirmation = "${input.kind.label} registrada · ${input.quantity} ${input.unit}. " +
                    "Saldo después del movimiento · ${result.balanceAfter} ${input.unit}."
                quantity = ""
                reference = ""
                reason = ""
                expanded = false
                onRegistered()
            } catch (failure: StockMovementRejected) {
                onPending(null)
                kind = input.kind
                quantity = input.quantity
                reference = input.reference
                reason = input.reason
                expanded = true
                error = failure.message
            } catch (failure: AuthFailure) {
                val message = failure.message.orEmpty()
                if (failure.sessionExpired) onSessionExpired(message) else error = message
            } finally {
                busy = false
            }
        }
    }

    if (!material.isActive && pending == null && confirmation == null && error == null) return

    Surface(Modifier.fillMaxWidth(), shape = RoundedCornerShape(16.dp)) {
        Column(Modifier.padding(20.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text("Movimiento de inventario", style = MaterialTheme.typography.h6)
            confirmation?.let { Text(it, color = MaterialTheme.colors.primary) }
            ErrorMessage(error)
            when {
                pending != null -> {
                    val input = pending.input
                    Text("${input.kind.label} · ${input.quantity} ${input.unit}")
                    Text("Referencia · ${input.reference}")
                    Text("Motivo · ${input.reason}")
                    if (!busy) Text("Confirma el resultado reintentando el mismo movimiento.")
                    Button(enabled = !busy, onClick = ::submit) {
                        Text(if (busy) "Registrando…" else "Reintentar registro")
                    }
                }
                expanded && material.isActive -> {
                    Row(Modifier.selectableGroup(), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                        for (choice in StockMovementKind.entries) {
                            Row(
                                Modifier.selectable(
                                    selected = kind == choice, onClick = { kind = choice }, role = Role.RadioButton,
                                ).padding(vertical = 12.dp, horizontal = 4.dp),
                                horizontalArrangement = Arrangement.spacedBy(8.dp),
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                RadioButton(selected = kind == choice, onClick = null)
                                Text(choice.label)
                            }
                        }
                    }
                    OutlinedTextField(quantity, { quantity = it }, Modifier.fillMaxWidth(),
                        label = { Text("Cantidad (${material.unit})") }, singleLine = true,
                        keyboardOptions = KeyboardOptions(
                            keyboardType = if (material.unit == "pza") KeyboardType.Number else KeyboardType.Decimal,
                        ))
                    OutlinedTextField(reference, { reference = it }, Modifier.fillMaxWidth(),
                        label = { Text("Referencia") }, singleLine = true)
                    OutlinedTextField(reason, { reason = it }, Modifier.fillMaxWidth(),
                        label = { Text("Motivo") }, minLines = 2)
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Button(onClick = ::submit) { Text("Registrar ${kind.label.lowercase()}") }
                        OutlinedButton(onClick = {
                            expanded = false
                            error = null
                        }) { Text("Cerrar formulario") }
                    }
                }
                material.isActive -> OutlinedButton(onClick = { expanded = true }) {
                    Text("Registrar entrada o salida")
                }
            }
        }
    }
}
