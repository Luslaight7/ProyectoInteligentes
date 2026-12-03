plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.plugin.compose")
}

if (layout.projectDirectory.file("google-services.json").asFile.isFile) {
    apply(plugin = "com.google.gms.google-services")
}

android {
    namespace = "mx.inventariointeligente"
    compileSdk {
        version = release(36) { minorApiLevel = 1 }
    }

    defaultConfig {
        applicationId = "mx.inventariointeligente"
        minSdk = 26
        targetSdk = 36
        versionCode = 1
        versionName = "0.1.0"
    }
}

dependencies {
    implementation(project(":shared"))
    implementation("androidx.activity:activity-compose:1.12.4")
    implementation(platform("com.google.firebase:firebase-bom:35.2.0"))
    implementation("com.google.firebase:firebase-messaging")
}
