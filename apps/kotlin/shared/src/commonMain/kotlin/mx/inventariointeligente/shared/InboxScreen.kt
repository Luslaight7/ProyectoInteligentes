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
    kind: InboxKind,
    materials: List<MaterialBalance>,
    selected: InboxTarget?,
    onSelected: (InboxTarget?) -> Unit,
    pushControls: AndroidPushControls?,
    onSessionExpired: (String) -> Unit,
    onBack: () -> Unit,
) {
    val reports = kind == InboxKind.REPORT
    val title = if (reports) "Historial de reportes" else "Bandeja de avisos"
    var notices by remember(session, kind) { mutableStateOf<List<InboxNotice>?>(null) }
    var error by remember(session, kind) { mutableStateOf<String?>(null) }
    var reload by remember(session, kind) { mutableStateOf(0) }
    LaunchedEffect(session, kind, reload) {
        notices = null
        error = null
        try {
            notices = api.listInbox(session).filter { it.kind == kind || (!reports && it.kind == InboxKind.RISK_GROUP) }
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
        OutlinedButton(onClick = onBack) { Text(if (reports) "Volver a abastecimiento" else "Volver a materiales") }
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically) {
            Text(title, style = MaterialTheme.typography.h5)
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
            current == null -> Text(if (reports) "Cargando reportes…" else "Cargando avisos…")
            current.isEmpty() -> Text(if (reports) "Todavía no hay reportes para tu cuenta."
                else "Todavía no hay avisos de riesgo para tu cuenta.")
            else -> LazyColumn(Modifier.fillMaxWidth().weight(1f), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                items(current, key = { "${it.kind.path}:${it.id}" }) { entry ->
                    Surface(Modifier.fillMaxWidth(), shape = RoundedCornerShape(12.dp)) {
                        Column(Modifier.clickable { onSelected(entry.target) }.padding(14.dp)) {
                            val count = entry.materialCount
                            Text(if (entry.kind == InboxKind.RISK_GROUP && count != null) "$count materiales con riesgo de faltante"
                                else entry.kind.label, fontWeight = FontWeight.SemiBold)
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
    val catalog = remember(materials) { materials.associateBy { it.materialId } }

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

    val report = detail as? ReportNotice
    if (report != null) {
        val rows = report.recommendations.map { recommendation ->
            val materialId = recommendation.materialId
            val reportMaterial = report.materials[materialId]
            val catalogMaterial = catalog[materialId]
            MaterialRecommendation(recommendation,
                reportMaterial?.name ?: catalogMaterial?.name ?: "Material sin ficha",
                reportMaterial?.sku ?: catalogMaterial?.sku.orEmpty())
        }
        PurchaseSuggestionBrowser(rows, report.localDay, "Volver al historial de reportes", onBack) {
            Text(notice.kind.label, style = MaterialTheme.typography.h5)
            Text("Fecha del reporte · ${report.localDay}")
            Text("Evaluado · ${inboxDateTime(report.evaluatedAt)}")
            if (report.activeIncidents.isNotEmpty()) {
                Text("Incidentes activos · ${report.activeIncidents.size}")
                report.activeIncidents.forEach {
                    Text(report.materials[it.materialId]?.sku ?: catalog[it.materialId]?.sku ?: "Material sin ficha")
                }
            }
        }
        return
    }
    val group = detail as? RiskGroupNotice
    if (group != null) {
        val alerts = group.alerts.associateBy { it.materialId }
        val rows = group.recommendations.mapNotNull { recommendation ->
            val alert = alerts[recommendation.materialId] ?: return@mapNotNull null
            MaterialRecommendation(recommendation, alert.name, alert.sku)
        }
        PurchaseSuggestionBrowser(rows, group.localDay, "Volver a avisos", onBack, detailExtras = { row ->
            val alert = alerts.getValue(row.recommendation.materialId)
            Text("Primer faltante al emitir el aviso · ${alert.firstShortage}")
            Text("Cantidad faltante estimada · ${alert.shortageQuantity} ${alert.unit}")
            alert.reasons.forEach { Text(riskReason(it)) }
            alert.closedAt?.let { Text("Incidente cerrado · ${inboxDateTime(it)}") }
        }) {
            Text("${group.alerts.size} materiales con riesgo de faltante", style = MaterialTheme.typography.h5)
            Text("Evaluación del aviso · ${inboxDateTime(group.evaluatedAt)}")
            Text("Semáforo según la prioridad de compra actual.")
        }
        return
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
            is ReportNotice, is RiskGroupNotice, null -> Unit
        }
    }
}
