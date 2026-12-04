package mx.inventariointeligente.shared

import io.ktor.client.HttpClient
import io.ktor.client.engine.android.Android

internal actual fun inventoryHttpClient(): HttpClient = HttpClient(Android) {
    inventoryTimeouts()
}
