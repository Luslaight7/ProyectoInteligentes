package mx.inventariointeligente.shared

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.MaterialTheme
import androidx.compose.material.OutlinedButton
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
internal fun InboxScreen(
    api: AuthApi,
    session: ActiveSession,
    materials: List<MaterialBalance>,
    selected: InboxTarget?,
    onSelected: (InboxTarget?) -> Unit,
    pushControls: AndroidPushControls?,
    onSessionExpired: (String) -> Unit,
    onBack: () -> Unit,
) {
    var notices by remember(session) { mutableStateOf<List<InboxNotice>?>(null) }
    var error by remember(session) { mutableStateOf<String?>(null) }
    var reload by remember(session) { mutableStateOf(0) }
    LaunchedEffect(session, reload) {
        notices = null
        error = null
        try {
            notices = api.listInbox(session)
        } catch (failure: AuthFailure) {
            val message = failure.message.orEmpty()
            if (failure.sessionExpired) onSessionExpired(message) else error = message
        }
    }

    val notice = selected
    if (notice != null) {
        InboxDetailScreen(api, session, notice, materials, onSessionExpired, onBack = { onSelected(null) })
        return
    }
    Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        OutlinedButton(onClick = onBack) { Text("Volver a materiales") }
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically) {
            Text("Bandeja de avisos", style = MaterialTheme.typography.h5)
            OutlinedButton(enabled = notices != null || error != null, onClick = { reload++ }) {
                Text(if (error == null) "Actualizar" else "Reintentar")
            }
        }
        if (pushControls != null) {
            Text(pushControls.message, style = MaterialTheme.typography.body2)
            pushControls.actionLabel?.let { label ->
                OutlinedButton(onClick = pushControls.onAction) { Text(label) }
            }
        }
        val current = notices
        when {
            error != null -> ErrorMessage(error)
            current == null -> Text("Cargando avisos…")
            current.isEmpty() -> Text("Todavía no hay avisos para tu cuenta.")
            else -> LazyColumn(Modifier.fillMaxWidth().weight(1f), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                items(current, key = { "${it.kind.path}:${it.id}" }) { entry ->
                    Surface(Modifier.fillMaxWidth(), shape = RoundedCornerShape(12.dp)) {
                        Column(Modifier.clickable { onSelected(entry.target) }.padding(14.dp)) {
                            Text(entry.kind.label, fontWeight = FontWeight.SemiBold)
                            Text(inboxDateTime(entry.evaluatedAt), style = MaterialTheme.typography.body2)
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun InboxDetailScreen(
    api: AuthApi,
    session: ActiveSession,
    notice: InboxTarget,
    materials: List<MaterialBalance>,
    onSessionExpired: (String) -> Unit,
    onBack: () -> Unit,
) {
    var detail by remember(session, notice) { mutableStateOf<InboxDetail?>(null) }
    var error by remember(session, notice) { mutableStateOf<String?>(null) }
    var reload by remember(session, notice) { mutableStateOf(0) }
    val codes = remember(materials) { materials.associate { it.materialId to it.sku } }

    LaunchedEffect(session, notice, reload) {
        error = null
        detail = null
        try {
            detail = api.getInboxDetail(session, notice)
        } catch (failure: AuthFailure) {
            val message = failure.message.orEmpty()
            if (failure.sessionExpired) onSessionExpired(message) else error = message
        }
    }

    LazyColumn(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        item {
            Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                OutlinedButton(onClick = onBack) { Text("Volver a avisos") }
                Text(notice.kind.label, style = MaterialTheme.typography.h5)
                detail?.let { Text("Evaluado · ${inboxDateTime(it.evaluatedAt)}") }
                if (error != null) {
                    ErrorMessage(error)
                    OutlinedButton(onClick = { reload++ }) { Text("Reintentar") }
                } else if (detail == null) {
                    Text("Cargando detalle…")
                }
            }
        }
        when (val current = detail) {
            is RiskNotice -> item {
                Surface(Modifier.fillMaxWidth(), shape = RoundedCornerShape(12.dp)) {
                    Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        Text(current.sku, fontWeight = FontWeight.SemiBold)
                        Text(if (current.action == "open") "Nuevo incidente" else "Actualización del incidente")
                        Text("Primer faltante previsto · ${current.firstShortage}")
                        Text("Cantidad faltante estimada · ${current.shortageQuantity} ${current.unit}")
                        Text(current.closedAt?.let { "Incidente cerrado · ${inboxDateTime(it)}" } ?: "Incidente activo")
                        current.reasons.forEach { Text(riskReason(it)) }
                    }
                }
            }
            is ReportNotice -> {
                item {
                    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        Text("Fecha del reporte · ${current.localDay}")
                        Text("Incidentes activos en el reporte · ${current.activeIncidents.size}")
                        current.activeIncidents.forEach { Text(codes[it.materialId] ?: it.materialId) }
                        if (current.recommendations.isEmpty()) Text("El reporte no incluye recomendaciones.")
                    }
                }
                items(current.recommendations, key = { it.materialId }) { recommendation ->
                    Surface(Modifier.fillMaxWidth(), shape = RoundedCornerShape(12.dp)) {
                        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                            Text(codes[recommendation.materialId] ?: recommendation.materialId, fontWeight = FontWeight.SemiBold)
                            RecommendationDetails(recommendation)
                        }
                    }
                }
            }
            null -> Unit
        }
    }
}
