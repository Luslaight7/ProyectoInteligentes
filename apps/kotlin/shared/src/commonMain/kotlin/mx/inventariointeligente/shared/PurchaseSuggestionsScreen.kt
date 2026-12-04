package mx.inventariointeligente.shared

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListState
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
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.Role as SemanticRole
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.async
import kotlinx.coroutines.coroutineScope

@Composable
internal fun ReplenishmentScreen(
    api: AuthApi,
    session: ActiveSession,
    onSessionExpired: (String) -> Unit,
    onBack: () -> Unit,
    onOpenReportHistory: (() -> Unit)?,
) {
    var snapshot by remember(session) { mutableStateOf<RecommendationSnapshot?>(null) }
    var balances by remember(session) { mutableStateOf<List<MaterialBalance>>(emptyList()) }
    var error by remember(session) { mutableStateOf<String?>(null) }
    var reload by remember(session) { mutableStateOf(0) }

    LaunchedEffect(session, reload) {
        try {
            val (recommendations, materials) = coroutineScope {
                val recommendations = async { api.listRecommendations(session) }
                val materials = async { api.listBalances(session) }
                recommendations.await() to materials.await()
            }
            balances = materials
            snapshot = recommendations
        } catch (failure: AuthFailure) {
            val message = failure.message.orEmpty()
            if (failure.sessionExpired) onSessionExpired(message) else error = message
        }
    }

    val result = snapshot
    if (result != null) {
        val catalog = remember(balances) { balances.filter { it.isActive }.associateBy { it.materialId } }
        val rows = remember(result, catalog) {
            result.recommendations.mapNotNull { recommendation ->
                val material = catalog[recommendation.materialId] ?: return@mapNotNull null
                MaterialRecommendation(recommendation, material.name, material.sku, material.quantity)
            }
        }
        PurchaseSuggestionBrowser(rows, result.localDay, "Volver a materiales", onBack) {
            Text("Abastecimiento", style = MaterialTheme.typography.h5)
            Text("Situación actual")
            Text("Fecha del cálculo · ${result.localDay}")
            OutlinedButton(onClick = { snapshot = null; error = null; reload++ }) {
                Text("Actualizar sugerencias")
            }
            if (rows.none { it.recommendation.priority != null }) {
                Text("Este corte operativo no tiene materiales con prioridad calculada.")
            }
            onOpenReportHistory?.let { OutlinedButton(onClick = it) { Text("Historial de reportes") } }
        }
    } else {
        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedButton(onClick = onBack) { Text("Volver a materiales") }
            Text("Abastecimiento", style = MaterialTheme.typography.h5)
            onOpenReportHistory?.let { OutlinedButton(onClick = it) { Text("Historial de reportes") } }
            if (error == null) {
                Text("Consultando sugerencias…")
            } else {
                ErrorMessage(error)
                OutlinedButton(onClick = { error = null; reload++ }) { Text("Reintentar") }
            }
        }
    }
}

@Composable
internal fun PurchaseSuggestionBrowser(
    rows: List<MaterialRecommendation>,
    localDay: String,
    backLabel: String,
    onBack: () -> Unit,
    detailExtras: @Composable (MaterialRecommendation) -> Unit = {},
    header: @Composable () -> Unit,
) {
    val grouped = remember(rows) { groupMaterialRecommendations(rows) }
    var selectedPriority by remember { mutableStateOf<RecommendationPriority?>(null) }
    var selectedMaterial by remember { mutableStateOf<String?>(null) }
    val material = rows.find { it.recommendation.materialId == selectedMaterial }
    val priority = selectedPriority
    val scroll = remember(priority, selectedMaterial) { LazyListState() }
    LazyColumn(Modifier.fillMaxWidth(), state = scroll, verticalArrangement = Arrangement.spacedBy(10.dp)) {
        item {
            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                when {
                    material != null -> OutlinedButton(onClick = { selectedMaterial = null }) { Text("Volver a números de parte") }
                    priority != null -> OutlinedButton(onClick = { selectedPriority = null }) { Text("Volver al semáforo") }
                    else -> OutlinedButton(onClick = onBack) { Text(backLabel) }
                }
                if (material == null && priority == null) header()
            }
        }
        when {
            material != null -> item(key = "detalle-${material.recommendation.materialId}") {
                Surface(Modifier.fillMaxWidth(), shape = RoundedCornerShape(12.dp)) {
                    Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                        Text(material.name, style = MaterialTheme.typography.h6)
                        if (material.sku.isNotEmpty()) Text("Número de parte · ${material.sku}")
                        material.physicalStock?.let { Text("Existencia física actual · $it ${material.recommendation.unit}") }
                        detailExtras(material)
                        RecommendationDetails(material.recommendation, localDay)
                    }
                }
            }
            priority != null -> {
                val parts = grouped[priority].orEmpty()
                item {
                    Text(priority.suggestionLabel(), style = MaterialTheme.typography.h6)
                    if (parts.isEmpty()) Text("No hay números de parte con esta prioridad.")
                }
                items(parts, key = { it.recommendation.materialId }) { row ->
                    Surface(Modifier.fillMaxWidth().clickable(role = SemanticRole.Button) {
                        selectedMaterial = row.recommendation.materialId
                    }, shape = RoundedCornerShape(12.dp)) {
                        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                            Text(row.sku.ifEmpty { row.name }, fontWeight = FontWeight.SemiBold)
                            if (row.sku.isNotEmpty()) Text(row.name)
                            Text(row.recommendation.quantityLabel)
                            row.recommendation.purchaseDeadline?.let { Text("Fecha límite · $it") }
                        }
                    }
                }
            }
            else -> item {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text("Selecciona un color para ver sus números de parte.")
                    for (group in listOf(RecommendationPriority.HIGH, RecommendationPriority.MEDIUM,
                        RecommendationPriority.PREVENTIVE, RecommendationPriority.UNKNOWN)) {
                        val count = grouped[group].orEmpty().size
                        val partLabel = if (count == 1) "número de parte" else "números de parte"
                        PriorityIndicator(group, "${group.suggestionLabel()} · $count $partLabel",
                            onClick = { selectedPriority = group })
                    }
                }
            }
        }
    }
}

private fun RecommendationPriority.suggestionLabel(): String = when (this) {
    RecommendationPriority.HIGH -> "Rojo · Compra urgente"
    RecommendationPriority.MEDIUM -> "Amarillo · Prioridad media"
    RecommendationPriority.PREVENTIVE -> "Verde · Compra preventiva"
    RecommendationPriority.UNKNOWN, RecommendationPriority.NOT_NEEDED -> "Gris · Sin prioridad"
}
