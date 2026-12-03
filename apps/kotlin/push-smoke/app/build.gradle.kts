plugins {
    id("com.android.application") version "9.1.1"
    id("com.google.gms.google-services") version "4.6.0" apply false
}

if (!providers.gradleProperty("smokeWithoutFirebase").isPresent) {
    apply(plugin = "com.google.gms.google-services")
}

android {
    namespace = "mx.inventariointeligente.pushdemo"
    compileSdk = 36

    defaultConfig {
        applicationId = "mx.inventariointeligente.pushdemo"
        minSdk = 26
        targetSdk = 36
        manifestPlaceholders["fcmUseFid"] = !providers.gradleProperty("smokeWithFcmToken").isPresent
    }
}

dependencies {
    implementation(platform("com.google.firebase:firebase-bom:35.2.0"))
    implementation("com.google.firebase:firebase-messaging")
}
