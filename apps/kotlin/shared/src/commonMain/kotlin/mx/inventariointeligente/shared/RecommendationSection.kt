package mx.inventariointeligente.shared

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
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
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.Role as SemanticRole
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp

@Composable
internal fun RecommendationSection(
    api: AuthApi,
    session: ActiveSession,
    materialId: String,
    onSessionExpired: (String) -> Unit,
) {
    var request by remember(session, materialId) { mutableStateOf(0) }
    var result by remember(session, materialId) { mutableStateOf<RecommendationResult?>(null) }
    var error by remember(session, materialId) { mutableStateOf<String?>(null) }
    val loading = request > 0 && result == null && error == null

    LaunchedEffect(session, materialId, request) {
        if (request == 0) return@LaunchedEffect
        try {
            result = api.getRecommendation(session, materialId)
        } catch (failure: AuthFailure) {
            val message = failure.message.orEmpty()
            if (failure.sessionExpired) onSessionExpired(message) else error = message
        }
    }

    Surface(Modifier.fillMaxWidth(), shape = RoundedCornerShape(16.dp)) {
        Column(Modifier.padding(20.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text("Recomendación de abastecimiento", style = MaterialTheme.typography.h6)
            Text("Horizonte de análisis · $RECOMMENDATION_HORIZON_DAYS días",
                style = MaterialTheme.typography.body2)
            val snapshot = result
            if (snapshot != null) {
                RecommendationDetails(snapshot.recommendation, snapshot.localDay)
            }
            ErrorMessage(error)
            OutlinedButton(enabled = !loading, onClick = {
                error = null
                result = null
                request++
            }) {
                Text(when {
                    loading -> "Consultando…"
                    error != null -> "Reintentar recomendación"
                    snapshot != null -> "Actualizar recomendación"
                    else -> "Consultar recomendación"
                })
            }
        }
    }
}

@Composable
internal fun RecommendationDetails(recommendation: Recommendation, localDay: String? = null) {
    PriorityIndicator(recommendation.displayPriority)
    Text(recommendation.status.label, fontWeight = FontWeight.SemiBold)
    Text(recommendation.quantityLabel)
    Text(recommendation.lead.label)
    localDay?.let { Text("Fecha del cálculo · $it", style = MaterialTheme.typography.body2) }
    recommendation.purchaseDeadline?.let { Text("Fecha límite sugerida · $it") }
    recommendation.firstShortage?.let { Text("Primer faltante previsto · $it") }
    recommendation.arrivalOn?.takeIf { recommendation.purchaseDeadline != null }
        ?.let { Text("Llegada estimada · $it") }
    val uncovered = recommendation.uncoveredDays
    if (uncovered != null && uncovered > 0) {
        Text(if (uncovered == 1) "1 día de cobertura fuera del horizonte"
            else "$uncovered días de cobertura fuera del horizonte")
    }
    recommendation.warnings.forEach {
        if (it != "coverage_outside_horizon" || uncovered == null || uncovered <= 0) {
            Text(recommendationWarning(it), color = MaterialTheme.colors.error)
        }
    }
}

internal data class MaterialRecommendation(
    val recommendation: Recommendation,
    val name: String,
    val sku: String,
    val physicalStock: String? = null,
)

internal fun groupMaterialRecommendations(rows: List<MaterialRecommendation>) =
    rows.sortedWith(compareBy<MaterialRecommendation> { it.recommendation.displayPriority.ordinal }
        .thenBy { it.recommendation.purchaseDeadline }.thenBy { it.sku })
        .groupBy {
            val priority = it.recommendation.displayPriority
            if (priority == RecommendationPriority.NOT_NEEDED) RecommendationPriority.UNKNOWN else priority
        }

@Composable
internal fun PriorityIndicator(
    priority: RecommendationPriority,
    label: String = priority.label,
    onClick: (() -> Unit)? = null,
) {
    val (accent, background) = when (priority) {
        RecommendationPriority.HIGH -> Color(0xFF981B1B) to Color(0xFFFCE8E6)
        RecommendationPriority.MEDIUM -> Color(0xFF614900) to Color(0xFFFFEAB0)
        RecommendationPriority.PREVENTIVE -> Color(0xFF176138) to Color(0xFFE0F4E7)
        RecommendationPriority.UNKNOWN, RecommendationPriority.NOT_NEEDED -> Color(0xFF415257) to Color(0xFFE9EFEE)
    }
    val modifier = if (onClick == null) Modifier else Modifier
        .fillMaxWidth().heightIn(min = 48.dp).clickable(role = SemanticRole.Button, onClick = onClick)
    Surface(modifier, shape = RoundedCornerShape(12.dp), color = background, contentColor = accent) {
        Row(
            Modifier.padding(horizontal = 10.dp, vertical = 6.dp),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Box(Modifier.size(10.dp).background(accent, CircleShape))
            Text(label, style = MaterialTheme.typography.body2, fontWeight = FontWeight.SemiBold)
        }
    }
}
