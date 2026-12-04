package mx.inventariointeligente.shared

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.systemBarsPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.AlertDialog
import androidx.compose.material.Button
import androidx.compose.material.MaterialTheme
import androidx.compose.material.OutlinedTextField
import androidx.compose.material.Surface
import androidx.compose.material.Text
import androidx.compose.material.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.launch

private val serverOrigin = Regex("""(https?)://([a-z0-9.-]+)(?::([0-9]{1,5}))?/?""", RegexOption.IGNORE_CASE)
private val dnsLabel = Regex("[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")

internal fun normalizeServerAddress(input: String, developmentAddress: String? = null): String? {
    val origin = serverOrigin.matchEntire(input.trim()) ?: return null
    val scheme = origin.groupValues[1].lowercase()
    val host = origin.groupValues[2].lowercase()
    val port = origin.groups[3]?.value?.toInt()
    if (port != null && port !in 1..65535) return null
    val labels = host.split('.')
    if (host.length > 253 || labels.any { !it.matches(dnsLabel) }) return null
    if (host.all { it.isDigit() || it == '.' } &&
        (labels.size != 4 || labels.any { it.toIntOrNull() !in 0..255 || it != it.toIntOrNull().toString() })
    ) return null
    val address = "$scheme://$host" + if (port == null) "" else ":$port"
    return address.takeIf { scheme == "https" || it == developmentAddress }
}

@Composable
fun InventoryConnection(
    savedAddress: String?,
    saveAddress: (String) -> Boolean,
    developmentAddress: String? = null,
    pushNotice: PushNoticeLink? = null,
    onPushNoticeHandled: () -> Unit = {},
    androidPush: (@Composable (AuthApi, ActiveSession) -> AndroidPushControls)? = null,
) {
    var address by remember {
        mutableStateOf(savedAddress?.let { normalizeServerAddress(it, developmentAddress) } ?: developmentAddress)
    }
    var editing by remember { mutableStateOf(false) }
    MaterialTheme(colors = InventoryColors) {
        val current = address
        if (current == null) {
            Surface(Modifier.fillMaxSize()) {
                Box(Modifier.systemBarsPadding(), contentAlignment = Alignment.Center) {
                    Text("Configura el servidor para iniciar sesión.", Modifier.padding(24.dp))
                }
            }
        } else key(current) {
            val api = remember { AuthApi(current) }
            DisposableEffect(api) { onDispose { api.close() } }
            InventoryApp(
                api,
                pushNotice,
                onPushNoticeHandled,
                androidPush = if (androidPush == null) null else { session -> androidPush(api, session) },
                serverSettings = { busy ->
                    TextButton(enabled = !busy, onClick = { editing = true }) { Text("Servidor") }
                },
            )
        }
        if (current == null || editing) {
            ServerDialog(
                current, developmentAddress, saveAddress,
                onCancel = current?.let { { editing = false } },
                onSaved = {
                    address = it
                    editing = false
                },
            )
        }
    }
}

@Composable
private fun ServerDialog(
    current: String?,
    developmentAddress: String?,
    saveAddress: (String) -> Boolean,
    onCancel: (() -> Unit)?,
    onSaved: (String) -> Unit,
) {
    var input by remember { mutableStateOf(current.orEmpty()) }
    var verified by remember { mutableStateOf<String?>(null) }
    var checking by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()

    AlertDialog(
        onDismissRequest = { if (!checking) onCancel?.invoke() },
        title = { Text("Servidor") },
        text = {
            Column(
                Modifier.fillMaxWidth().verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                OutlinedTextField(
                    input,
                    {
                        input = it
                        verified = null
                        error = null
                    },
                    Modifier.fillMaxWidth(),
                    enabled = !checking,
                    singleLine = true,
                    label = { Text("Dirección del servidor") },
                    placeholder = { Text("https://192.168.1.20:8443") },
                )
                TextButton(enabled = !checking, onClick = {
                    val candidate = normalizeServerAddress(input, developmentAddress)
                    if (candidate == null) {
                        error = "Escribe una dirección HTTPS válida, con el puerto si corresponde."
                    } else {
                        checking = true
                        error = null
                        verified = null
                        scope.launch {
                            val api = AuthApi(candidate)
                            try {
                                api.checkHealth()
                                verified = candidate
                            } catch (failure: AuthFailure) {
                                error = failure.message
                            } finally {
                                api.close()
                                checking = false
                            }
                        }
                    }
                }) { Text(if (checking) "Comprobando…" else "Probar conexión") }
                if (verified != null) Text("Conexión verificada.")
                ErrorMessage(error)
            }
        },
        confirmButton = {
            Button(enabled = verified != null && !checking, onClick = {
                verified?.let {
                    if (saveAddress(it)) onSaved(it) else error = "No se pudo guardar la dirección en este dispositivo."
                }
            }) { Text("Guardar") }
        },
        dismissButton = if (onCancel == null) null else {
            { TextButton(enabled = !checking, onClick = onCancel) { Text("Cancelar") } }
        },
    )
}
