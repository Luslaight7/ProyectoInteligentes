package mx.inventariointeligente.shared

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.Button
import androidx.compose.material.MaterialTheme
import androidx.compose.material.OutlinedButton
import androidx.compose.material.OutlinedTextField
import androidx.compose.material.RadioButton
import androidx.compose.material.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.Role as SemanticRole
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.launch
import kotlinx.serialization.Serializable

@Serializable
internal data class MaterialCreateInput(val sku: String, val name: String, val unit: String)

@Serializable
internal data class CreatedMaterial(val id: String)

private val materialSku = Regex("^[A-Z0-9][A-Z0-9_-]{0,39}$")

internal fun materialCreateError(input: MaterialCreateInput): String? = when {
    !input.sku.matches(materialSku) ->
        "Usa de 1 a 40 caracteres. Empieza con una letra o un número y usa guiones en lugar de espacios."
    input.name.length !in 1..120 -> "Escribe un nombre de 1 a 120 caracteres."
    else -> null
}

private enum class MaterialUnit(val code: String, val label: String) {
    PIECES("pza", "Piezas"),
    METERS("m", "Metros"),
    KILOGRAMS("kg", "Kilogramos"),
}

@Composable
internal fun MaterialCreateScreen(
    api: AuthApi,
    session: ActiveSession,
    onSessionExpired: (String) -> Unit,
    onCreated: (String) -> Unit,
    onBack: () -> Unit,
) {
    var sku by remember { mutableStateOf("") }
    var name by remember { mutableStateOf("") }
    var unit by remember { mutableStateOf(MaterialUnit.PIECES) }
    var error by remember { mutableStateOf<String?>(null) }
    var saving by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()

    fun submit() {
        if (saving) return
        val input = MaterialCreateInput(sku.trim().uppercase(), name.trim(), unit.code)
        error = materialCreateError(input)
        if (error != null) return
        saving = true
        scope.launch {
            try {
                onCreated(api.createMaterial(session, input))
            } catch (failure: AuthFailure) {
                val message = failure.message.orEmpty()
                if (failure.sessionExpired) onSessionExpired(message) else error = message
            } finally {
                saving = false
            }
        }
    }

    Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState()),
        verticalArrangement = Arrangement.spacedBy(10.dp)) {
        OutlinedButton(enabled = !saving, onClick = onBack) { Text("Volver a materiales") }
        Text("Nuevo material", style = MaterialTheme.typography.h5)
        OutlinedTextField(sku, { sku = it; error = null }, Modifier.fillMaxWidth(), singleLine = true,
            enabled = !saving, label = { Text("Número de parte") })
        OutlinedTextField(name, { name = it; error = null }, Modifier.fillMaxWidth(), singleLine = true,
            enabled = !saving, label = { Text("Nombre del material") })
        Text("Unidad")
        FlowRow(Modifier.selectableGroup(), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            for (option in MaterialUnit.entries) {
                Row(Modifier.selectable(selected = unit == option, enabled = !saving, role = SemanticRole.RadioButton,
                    onClick = { unit = option; error = null }).padding(vertical = 10.dp, horizontal = 4.dp),
                    horizontalArrangement = Arrangement.spacedBy(6.dp), verticalAlignment = Alignment.CenterVertically) {
                    RadioButton(selected = unit == option, enabled = !saving, onClick = null)
                    Text(option.label)
                }
            }
        }
        ErrorMessage(error)
        Button(enabled = !saving, onClick = ::submit) {
            Text(if (saving) "Guardando…" else "Guardar material")
        }
    }
}
