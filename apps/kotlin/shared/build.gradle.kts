plugins {
    kotlin("multiplatform")
    kotlin("plugin.serialization")
    id("com.android.kotlin.multiplatform.library")
    id("org.jetbrains.kotlin.plugin.compose")
    id("org.jetbrains.compose")
}

kotlin {
    jvm()
    android {
        namespace = "mx.inventariointeligente.shared"
        compileSdk {
            version = release(36) { minorApiLevel = 1 }
        }
        minSdk = 26
    }

    sourceSets {
        commonMain.dependencies {
            implementation("org.jetbrains.compose.foundation:foundation:1.10.3")
            implementation("org.jetbrains.compose.material:material:1.10.3")
            implementation("io.ktor:ktor-client-core:3.6.2")
            implementation("org.jetbrains.kotlinx:kotlinx-serialization-json:1.11.0")
        }
        androidMain.dependencies {
            implementation("io.ktor:ktor-client-android:3.6.2")
        }
        jvmMain.dependencies {
            implementation("io.ktor:ktor-client-java:3.6.2")
        }
        jvmTest.dependencies {
            implementation(kotlin("test"))
            implementation("io.ktor:ktor-client-mock:3.6.2")
        }
    }
}
