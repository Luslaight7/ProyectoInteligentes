package mx.inventariointeligente

import android.content.Intent
import android.content.pm.ApplicationInfo
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import mx.inventariointeligente.shared.InventoryConnection
import mx.inventariointeligente.shared.PushNoticeLink

class MainActivity : ComponentActivity() {
    private var pushNotice by mutableStateOf<PushNoticeLink?>(null)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        createInventoryNotificationChannel(this)
        pushNotice = intent.inventoryNotice()
        val preferences = getSharedPreferences("connection", MODE_PRIVATE)
        val savedAddress = preferences.getString("serverAddress", null)
        val developmentAddress = "http://10.0.2.2:8000".takeIf {
            applicationInfo.flags and ApplicationInfo.FLAG_DEBUGGABLE != 0
        }
        setContent {
            InventoryConnection(
                savedAddress = savedAddress,
                saveAddress = { preferences.edit().putString("serverAddress", it).commit() },
                developmentAddress = developmentAddress,
                pushNotice = pushNotice,
                onPushNoticeHandled = {
                    pushNotice = null
                    intent.removeExtra("kind")
                    intent.removeExtra("notice_id")
                },
                androidPush = { api, session -> rememberAndroidPushControls(this, api, session) },
            )
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        intent.inventoryNotice()?.let { pushNotice = it }
    }

}

private fun Intent.inventoryNotice(): PushNoticeLink? =
    PushNoticeLink.fromPayload(getStringExtra("kind"), getStringExtra("notice_id"))
