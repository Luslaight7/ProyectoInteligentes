package mx.inventariointeligente

import android.Manifest
import android.app.NotificationManager
import android.content.Context
import android.os.Build
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import com.google.android.gms.tasks.Task
import com.google.firebase.FirebaseApp
import com.google.firebase.messaging.FirebaseMessaging
import kotlinx.coroutines.launch
import kotlinx.coroutines.suspendCancellableCoroutine
import mx.inventariointeligente.shared.ActiveSession
import mx.inventariointeligente.shared.AndroidPushControls
import mx.inventariointeligente.shared.AuthApi
import mx.inventariointeligente.shared.AuthFailure
import kotlin.coroutines.resume
import kotlin.coroutines.resumeWithException
import kotlin.coroutines.cancellation.CancellationException

@Composable
internal fun rememberAndroidPushControls(
    activity: ComponentActivity, api: AuthApi, session: ActiveSession,
): AndroidPushControls {
    val configured = remember(activity) { FirebaseApp.getApps(activity).isNotEmpty() }
    if (!configured) return AndroidPushControls("Esta compilación requiere la configuración de Firebase para activar avisos push.")

    val prefs = remember(activity) { activity.getSharedPreferences("inventory_push", Context.MODE_PRIVATE) }
    val key = "enabled_${session.profile.id}"
    var enabled by remember(session) { mutableStateOf(prefs.getBoolean(key, false)) }
    val manager = remember(activity) { activity.getSystemService(NotificationManager::class.java) }
    var permitted by remember(session) { mutableStateOf(manager.areNotificationsEnabled()) }
    var attempt by remember(session) { mutableStateOf(0) }
    var deviceId by remember(session) { mutableStateOf<String?>(null) }
    var busy by remember(session) { mutableStateOf(false) }
    var revoking by remember(session) { mutableStateOf(false) }
    var error by remember(session) { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()
    val tokenRevision by messagingTokenRevision.collectAsState()

    fun savePreference(value: Boolean) {
        prefs.edit().putBoolean(key, value).apply()
        enabled = value
    }

    val permission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        permitted = granted && manager.areNotificationsEnabled()
        if (permitted) savePreference(true)
        else error = "Permite las notificaciones de Inventario Inteligente en los ajustes de Android."
    }

    LaunchedEffect(session, enabled, permitted, tokenRevision, attempt, revoking) {
        if (!enabled || !permitted || revoking) return@LaunchedEffect
        busy = true
        error = null
        try {
            val token = FirebaseMessaging.getInstance().token.awaitRegistration()
            val previous = deviceId
            val registered = api.registerAndroidPush(session, token)
            deviceId = registered
            if (previous != null && previous != registered) api.revokeAndroidPush(session, previous)
        } catch (failure: CancellationException) {
            throw failure
        } catch (failure: AuthFailure) {
            error = failure.message
        } catch (_: Exception) {
            error = "Firebase no confirmó el registro del dispositivo. Intenta de nuevo."
        } finally {
            busy = false
        }
    }

    if (busy || revoking) return AndroidPushControls("Actualizando vínculo de avisos push…")
    val registered = deviceId
    if (registered != null) {
        return AndroidPushControls(error ?: "Avisos push vinculados a tu cuenta.", "Desvincular avisos push") {
            revoking = true
            error = null
            scope.launch {
                try {
                    api.revokeAndroidPush(session, registered)
                    savePreference(false)
                    deviceId = null
                } catch (failure: AuthFailure) {
                    error = failure.message
                } finally {
                    revoking = false
                }
            }
        }
    }
    return AndroidPushControls(
        error ?: "Activa los avisos push para recibirlos en este dispositivo.",
        if (enabled) "Reintentar vínculo push" else "Activar avisos push",
    ) {
        error = null
        permitted = manager.areNotificationsEnabled()
        if (permitted) {
            savePreference(true)
            attempt++
        } else if (Build.VERSION.SDK_INT >= 33) {
            permission.launch(Manifest.permission.POST_NOTIFICATIONS)
        } else {
            error = "Permite las notificaciones de Inventario Inteligente en los ajustes de Android."
        }
    }
}

private suspend fun Task<String>.awaitRegistration(): String = suspendCancellableCoroutine { continuation ->
    addOnCompleteListener { task ->
        if (continuation.isActive) {
            if (task.isSuccessful) continuation.resume(task.result)
            else continuation.resumeWithException(IllegalStateException("Firebase no confirmó el registro."))
        }
    }
}
