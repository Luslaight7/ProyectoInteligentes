package mx.inventariointeligente

import android.content.Intent
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import mx.inventariointeligente.shared.AuthApi
import mx.inventariointeligente.shared.InventoryApp
import mx.inventariointeligente.shared.PushNoticeLink

class MainActivity : ComponentActivity() {
    private val api = AuthApi("http://10.0.2.2:8000")
    private var pushNotice by mutableStateOf<PushNoticeLink?>(null)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        createInventoryNotificationChannel(this)
        pushNotice = intent.inventoryNotice()
        setContent {
            InventoryApp(
                api, pushNotice,
                onPushNoticeHandled = {
                    pushNotice = null
                    intent.removeExtra("kind")
                    intent.removeExtra("notice_id")
                },
                androidPush = { session -> rememberAndroidPushControls(this, api, session) },
            )
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        intent.inventoryNotice()?.let { pushNotice = it }
    }

    override fun onDestroy() {
        api.close()
        super.onDestroy()
    }
}

private fun Intent.inventoryNotice(): PushNoticeLink? =
    PushNoticeLink.fromPayload(getStringExtra("kind"), getStringExtra("notice_id"))
