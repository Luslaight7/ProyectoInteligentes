package mx.inventariointeligente

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.net.Uri
import com.google.firebase.messaging.FirebaseMessagingService
import com.google.firebase.messaging.RemoteMessage
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.update
import mx.inventariointeligente.shared.PushNoticeLink

private const val INVENTORY_CHANNEL = "inventario"
internal val messagingTokenRevision = MutableStateFlow(0)

internal fun createInventoryNotificationChannel(context: Context) {
    val manager = context.getSystemService(NotificationManager::class.java)
    manager.createNotificationChannel(
        NotificationChannel(INVENTORY_CHANNEL, "Avisos de inventario", NotificationManager.IMPORTANCE_DEFAULT),
    )
}

class InventoryMessagingService : FirebaseMessagingService() {
    override fun onNewToken(token: String) {
        messagingTokenRevision.update { it + 1 }
    }

    override fun onMessageReceived(message: RemoteMessage) {
        val notice = PushNoticeLink.fromPayload(message.data["kind"], message.data["notice_id"]) ?: return
        val manager = getSystemService(NotificationManager::class.java)
        if (!manager.areNotificationsEnabled()) return
        createInventoryNotificationChannel(this)
        val intent = Intent(this, MainActivity::class.java).apply {
            data = Uri.parse("inventario://aviso/${notice.kind}/${notice.noticeId}")
            putExtra("kind", notice.kind)
            putExtra("notice_id", notice.noticeId)
            addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP)
        }
        val tap = PendingIntent.getActivity(this, 0, intent, PendingIntent.FLAG_IMMUTABLE)
        val count = message.data["material_count"]?.toIntOrNull()
        val body = when (notice.kind) {
            "report" -> "Hay un reporte de abastecimiento disponible."
            "risk_group" -> if (count != null && count > 1) "$count materiales con riesgo de faltante"
                else "Hay materiales con riesgo de faltante."
            else -> "Hay un aviso de abastecimiento disponible."
        }
        manager.notify(notice.noticeId, 0, Notification.Builder(this, INVENTORY_CHANNEL)
            .setSmallIcon(android.R.drawable.ic_dialog_info)
            .setContentTitle("Inventario Inteligente")
            .setContentText(body)
            .setVisibility(Notification.VISIBILITY_PRIVATE)
            .setAutoCancel(true)
            .setContentIntent(tap)
            .build())
    }
}
