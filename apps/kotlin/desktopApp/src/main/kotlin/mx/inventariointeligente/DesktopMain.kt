package mx.inventariointeligente

import androidx.compose.ui.graphics.painter.BitmapPainter
import androidx.compose.ui.graphics.toComposeImageBitmap
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Window
import androidx.compose.ui.window.application
import androidx.compose.ui.window.rememberWindowState
import java.util.prefs.Preferences
import mx.inventariointeligente.shared.InventoryConnection
import org.jetbrains.skia.Image

fun main() {
    val preferences = Preferences.userNodeForPackage(DesktopSettings::class.java)
    val address = preferences.get("serverAddress", null)
    val developmentAddress = "http://127.0.0.1:8000".takeIf {
        System.getProperty("inventario.development") == "true"
    }
    val icon = DesktopSettings::class.java.getResourceAsStream("/inventario.png")
        ?.use { BitmapPainter(Image.makeFromEncoded(it.readBytes()).toComposeImageBitmap()) }
    application {
        Window(
            onCloseRequest = ::exitApplication,
            title = "Inventario Inteligente",
            icon = icon,
            state = rememberWindowState(width = 970.dp, height = 690.dp),
        ) {
            InventoryConnection(
                savedAddress = address,
                developmentAddress = developmentAddress,
                saveAddress = { value ->
                    runCatching {
                        preferences.put("serverAddress", value)
                        preferences.flush()
                    }.isSuccess
                },
            )
        }
    }
}

private object DesktopSettings
