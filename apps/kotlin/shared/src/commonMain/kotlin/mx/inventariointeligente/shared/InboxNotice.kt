package mx.inventariointeligente.shared

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlin.time.Instant

internal val Role.canReadInbox: Boolean get() = this == Role.ADM || this == Role.COM

@Serializable
internal enum class InboxKind(val path: String, val label: String) {
    @SerialName("risk") RISK("risk", "Alerta de faltante"),
    @SerialName("risk_group") RISK_GROUP("risk_group", "Alertas de faltantes"),
    @SerialName("report") REPORT("report", "Reporte de abastecimiento"),
}

@Serializable
internal data class InboxNotice(
    val id: String,
    val kind: InboxKind,
    @SerialName("evaluated_at") val evaluatedAt: String,
    @SerialName("material_count") val materialCount: Int? = null,
) {
    val target: InboxTarget get() = InboxTarget(id, kind)
}

internal data class InboxTarget(val id: String, val kind: InboxKind)

internal sealed interface InboxDetail {
    val id: String
    val kind: InboxKind
    val evaluatedAt: String
}

@Serializable
internal data class RiskNotice(
    override val id: String,
    override val kind: InboxKind,
    @SerialName("evaluated_at") override val evaluatedAt: String,
    val sku: String,
    val name: String = sku,
    @SerialName("material_id") val materialId: String = "",
    val unit: String,
    val action: String,
    @SerialName("first_shortage") val firstShortage: String,
    @SerialName("shortage_quantity") val shortageQuantity: String,
    val reasons: List<String>,
    @SerialName("closed_at") val closedAt: String?,
) : InboxDetail

@Serializable
internal data class RiskGroupNotice(
    override val id: String,
    override val kind: InboxKind,
    @SerialName("evaluated_at") override val evaluatedAt: String,
    @SerialName("local_day") val localDay: String,
    val alerts: List<RiskNotice>,
    val recommendations: List<Recommendation>,
) : InboxDetail

@Serializable
internal data class ReportNotice(
    override val id: String,
    override val kind: InboxKind,
    @SerialName("evaluated_at") override val evaluatedAt: String,
    @SerialName("local_day") val localDay: String,
    val recommendations: List<Recommendation>,
    @SerialName("active_incidents") val activeIncidents: List<InboxIncident>,
    val materials: Map<String, ReportMaterial> = emptyMap(),
) : InboxDetail

@Serializable
internal data class ReportMaterial(val sku: String, val name: String)

@Serializable
internal data class InboxIncident(@SerialName("material_id") val materialId: String)

internal fun inboxDateTime(date: String): String {
    val utc = Instant.parseOrNull(date) ?: return date
    return utc.toString().take(16).replace('T', ' ') + " UTC"
}

internal fun riskReason(code: String): String = when (code) {
    "new_shortage" -> "Se detectó un nuevo faltante previsto."
    "earlier_shortage" -> "Se adelantó la fecha del primer faltante."
    "larger_shortage" -> "Aumentó la cantidad faltante prevista."
    "positive_after_zero" -> "Se prevé un faltante donde antes era cero."
    else -> "Motivo adicional del servidor ($code)."
}
