package mx.inventariointeligente.shared

import io.ktor.client.HttpClient
import io.ktor.client.engine.java.Java
import java.security.KeyStore
import java.security.Security
import javax.net.ssl.SSLContext
import javax.net.ssl.TrustManagerFactory

internal actual fun inventoryHttpClient(): HttpClient = HttpClient(Java) {
    inventoryTimeouts()
    if (!Security.getProviders("KeyStore.Windows-ROOT").isNullOrEmpty()) {
        val roots = KeyStore.getInstance("Windows-ROOT").apply { load(null, null) }
        val trust = TrustManagerFactory.getInstance(TrustManagerFactory.getDefaultAlgorithm())
        trust.init(roots)
        val context = SSLContext.getInstance("TLS").apply { init(null, trust.trustManagers, null) }
        engine { config { sslContext(context) } }
    }
}
