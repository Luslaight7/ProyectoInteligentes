import org.jetbrains.compose.desktop.application.dsl.TargetFormat

plugins {
    kotlin("jvm")
    id("org.jetbrains.compose")
    id("org.jetbrains.kotlin.plugin.compose")
}

dependencies {
    implementation(project(":shared"))
    implementation(compose.desktop.currentOs)
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-swing:1.10.2")
}

compose.desktop {
    application {
        mainClass = "mx.inventariointeligente.DesktopMainKt"
        nativeDistributions {
            targetFormats(TargetFormat.Exe)
            packageName = "Inventario Inteligente"
            packageVersion = providers.gradleProperty("inventoryVersion").get()
            vendor = "Inventario Inteligente"
            description = "Sistema de predicción y abastecimiento de inventario"
            modules("java.net.http", "java.prefs", "jdk.crypto.ec", "jdk.crypto.mscapi")
            windows {
                iconFile.set(project.file("inventario.ico"))
                perUserInstall = true
                shortcut = true
                menu = true
                menuGroup = "Inventario Inteligente"
                upgradeUuid = "085a5b10-f823-4bae-afe8-b3027332d2cc"
            }
        }
    }
}

tasks.withType<JavaExec>().matching { it.name == "run" }.configureEach {
    systemProperty("inventario.development", "true")
}
