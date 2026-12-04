plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.plugin.compose")
}

if (layout.projectDirectory.file("google-services.json").asFile.isFile) {
    apply(plugin = "com.google.gms.google-services")
}

val signingDir = providers.environmentVariable("INVENTARIO_ANDROID_SIGNING_DIR").orNull?.let { file(it) }

android {
    namespace = "mx.inventariointeligente"
    compileSdk {
        version = release(36) { minorApiLevel = 1 }
    }

    defaultConfig {
        applicationId = "mx.inventariointeligente"
        minSdk = 26
        targetSdk = 36
        versionCode = providers.gradleProperty("inventoryAndroidVersionCode").get().toInt()
        versionName = providers.gradleProperty("inventoryVersion").get()
    }

    signingDir?.let { directory ->
        val password = directory.resolve("password.txt").readText().trim()
        val releaseSigning = signingConfigs.create("inventoryRelease") {
            storeFile = directory.resolve("inventario-android.p12")
            storeType = "PKCS12"
            storePassword = password
            keyAlias = "inventario-android"
            keyPassword = password
        }
        buildTypes.named("release") { signingConfig = releaseSigning }
    }
}

dependencies {
    implementation(project(":shared"))
    implementation("androidx.activity:activity-compose:1.12.4")
    implementation(platform("com.google.firebase:firebase-bom:35.2.0"))
    implementation("com.google.firebase:firebase-messaging")
}
