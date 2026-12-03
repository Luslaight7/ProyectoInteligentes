package mx.inventariointeligente.pushdemo;

import android.app.Notification;
import android.app.NotificationManager;

import com.google.firebase.messaging.FirebaseMessagingService;
import com.google.firebase.messaging.RemoteMessage;

public final class PushService extends FirebaseMessagingService {
    @Override
    public void onRegistered(String installationId) {
        getSharedPreferences("installation", MODE_PRIVATE).edit().putString("fid", installationId).apply();
    }

    @Override
    public void onNewToken(String token) {
        getSharedPreferences("installation", MODE_PRIVATE).edit().putString("token", token).apply();
    }

    @Override
    public void onMessageReceived(RemoteMessage message) {
        String noticeId = message.getData().get("notice_id");
        if (noticeId == null || !noticeId.matches("[0-9a-f-]{36}")) {
            return;
        }
        getSharedPreferences("installation", MODE_PRIVATE).edit().putString("received_notice", noticeId).apply();
        NotificationManager notifications = getSystemService(NotificationManager.class);
        if (notifications.areNotificationsEnabled()) {
            Notification notice = new Notification.Builder(this, "inventario")
                    .setSmallIcon(android.R.drawable.ic_dialog_info)
                    .setContentTitle("Inventario Inteligente")
                    .setContentText("El aviso de abastecimiento llegó al emulador.")
                    .setVisibility(Notification.VISIBILITY_PRIVATE)
                    .build();
            notifications.notify(noticeId, 0, notice);
        }
    }
}
