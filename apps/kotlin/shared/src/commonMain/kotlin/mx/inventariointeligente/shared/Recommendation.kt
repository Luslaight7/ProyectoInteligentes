package mx.inventariointeligente.shared

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

internal const val RECOMMENDATION_HORIZON_DAYS = 30

@Serializable
internal data class RecommendationSnapshot(
    @SerialName("local_day") val localDay: String,
    val recommendations: List<Recommendation>,
)

internal data class RecommendationResult(val localDay: String, val recommendation: Recommendation)

@Serializable
internal enum class RecommendationStatus(val label: String) {
    @SerialName("calculable") CALCULABLE("Calculable"),
    @SerialName("no_need") NO_NEED("Sin necesidad de compra"),
    @SerialName("partial") PARTIAL("Recomendación parcial"),
    @SerialName("not_calculable") NOT_CALCULABLE("No calculable"),
}

internal enum class RecommendationPriority(val label: String) {
    HIGH("Prioridad alta"),
    MEDIUM("Prioridad media"),
    PREVENTIVE("Prioridad preventiva"),
    UNKNOWN("Sin prioridad calculable"),
    NOT_NEEDED("Sin prioridad de compra"),
}

@Serializable
internal data class Recommendation(
    @SerialName("material_id") val materialId: String,
    val unit: String,
    val status: RecommendationStatus,
    val quantity: String?,
    @SerialName("purchase_deadline") val purchaseDeadline: String?,
    val priority: String?,
    @SerialName("uncovered_days") val uncoveredDays: Int?,
    val lead: RecommendationLead,
    val warnings: List<String>,
    @SerialName("first_shortage") val firstShortage: String? = null,
    @SerialName("arrival_on") val arrivalOn: String? = null,
) {
    val displayPriority: RecommendationPriority
        get() = when (priority) {
            "Alta" -> RecommendationPriority.HIGH
            "Media" -> RecommendationPriority.MEDIUM
            "Preventiva" -> RecommendationPriority.PREVENTIVE
            null -> if (status == RecommendationStatus.NO_NEED) RecommendationPriority.NOT_NEEDED
                else RecommendationPriority.UNKNOWN
            else -> RecommendationPriority.UNKNOWN
        }

    val quantityLabel: String
        get() {
            val amount = quantity ?: return "Cantidad sugerida · No calculable"
            val label = if (status == RecommendationStatus.PARTIAL) "Cantidad con los datos disponibles"
                else "Cantidad sugerida"
            return "$label · $amount $unit"
        }
}

@Serializable
internal data class RecommendationLead(
    val days: Int?,
    val source: String,
    val provisional: Boolean,
) {
    val label: String
        get() {
            val leadDays = days ?: return "Plazo de entrega · Sin estimación"
            val unit = if (leadDays == 1) "día" else "días"
            val detail = when (source) {
                "manual" -> " (configurado)"
                "p80" -> if (provisional) " (histórico provisional)" else " (histórico)"
                else -> ""
            }
            return "Plazo de entrega · $leadDays $unit$detail"
        }
}

internal fun recommendationWarning(code: String): String = when (code) {
    "incomplete_demand" -> "Faltan datos de demanda para el cálculo."
    "coverage_outside_horizon" -> "Parte de la cobertura solicitada queda fuera del horizonte consultado."
    "coverage_not_configured" -> "Faltan los días de cobertura de este material."
    "unknown_lead_time" -> "Falta un plazo de entrega configurado o un historial suficiente para estimarlo."
    "unknown_safety_stock" -> "El stock de seguridad no pudo calcularse."
    "shortage_before_purchase_available" -> "Se prevé un faltante antes de poder usar el material de una nueva compra."
    "insufficient_forecast_errors" -> "Faltan errores de pronóstico válidos para estimar el stock de seguridad dinámico."
    "minimum_not_configured" -> "Falta configurar el stock mínimo."
    "incomplete_configuration" -> "La configuración del stock de seguridad está incompleta."
    else -> "El servidor indicó una advertencia adicional ($code)."
}
