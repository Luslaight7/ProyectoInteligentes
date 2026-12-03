package mx.inventariointeligente

import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Window
import androidx.compose.ui.window.application
import androidx.compose.ui.window.rememberWindowState
import mx.inventariointeligente.shared.AuthApi
import mx.inventariointeligente.shared.InventoryApp

fun main() {
    val api = AuthApi("http://127.0.0.1:8000")
    try {
        application {
            Window(
                onCloseRequest = ::exitApplication,
                title = "Inventario Inteligente",
                state = rememberWindowState(width = 970.dp, height = 690.dp),
            ) { InventoryApp(api) }
        }
    } finally {
        api.close()
    }
}
