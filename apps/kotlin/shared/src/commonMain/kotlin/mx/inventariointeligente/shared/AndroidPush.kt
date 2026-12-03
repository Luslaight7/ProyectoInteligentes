package mx.inventariointeligente.shared

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlin.uuid.Uuid

class PushNoticeLink private constructor(internal val target: InboxTarget) {
    val noticeId: String get() = target.id
    val kind: String get() = target.kind.path

    companion object {
        fun fromPayload(kind: String?, noticeId: String?): PushNoticeLink? {
            val type = InboxKind.entries.firstOrNull { it.path == kind } ?: return null
            val uuid = noticeId?.let(Uuid::parseOrNull) ?: return null
            return PushNoticeLink(InboxTarget(uuid.toString(), type))
        }
    }
}

data class AndroidPushControls(val message: String, val actionLabel: String? = null, val onAction: () -> Unit = {})

@Serializable
internal class AndroidDeviceRegistration(@SerialName("registration_token") val token: String)

@Serializable
internal class AndroidDevice(val id: String)
