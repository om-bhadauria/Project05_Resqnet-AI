import java.util.Properties
import java.io.FileInputStream

plugins {
    id("com.android.application")
    id("kotlin-android")
    // The Flutter Gradle Plugin must be applied after the Android and Kotlin Gradle plugins.
    id("dev.flutter.flutter-gradle-plugin")
}

val keystoreProperties = Properties()
val keystorePropertiesFile = rootProject.file("key.properties")
if (keystorePropertiesFile.exists()) {
    keystoreProperties.load(FileInputStream(keystorePropertiesFile))
}

android {
    namespace = "com.resqnet.citizen"
    compileSdk = flutter.compileSdkVersion
    ndkVersion = flutter.ndkVersion

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    defaultConfig {
        applicationId = "com.resqnet.citizen"
        // You can update the following values to match your application needs.
        // For more information, see: https://flutter.dev/to/review-gradle-config.
        minSdk = flutter.minSdkVersion
        targetSdk = flutter.targetSdkVersion
        versionCode = flutter.versionCode
        versionName = flutter.versionName
    }

    // Two installable variants that share the same Dart source and UI:
    //  - live: backend-connected reporting (com.resqnet.citizen)
    //  - demo: standalone local simulation (com.resqnet.citizen.demo)
    flavorDimensions += "mode"

    productFlavors {
        create("live") {
            dimension = "mode"
            applicationId = "com.resqnet.citizen"
            resValue("string", "app_name", "RESQNET Citizen")
        }
        create("demo") {
            dimension = "mode"
            applicationId = "com.resqnet.citizen.demo"
            resValue("string", "app_name", "RESQNET Citizen Demo")
        }
    }

    signingConfigs {
        create("release") {
            val keyAliasVal = keystoreProperties.getProperty("keyAlias")
            val keyPasswordVal = keystoreProperties.getProperty("keyPassword")
            val storePasswordVal = keystoreProperties.getProperty("storePassword")
            val storeFilePath = keystoreProperties.getProperty("storeFile")

            if (!keyAliasVal.isNullOrEmpty() &&
                !keyPasswordVal.isNullOrEmpty() &&
                !storePasswordVal.isNullOrEmpty() &&
                !storeFilePath.isNullOrEmpty()) {
                keyAlias = keyAliasVal
                keyPassword = keyPasswordVal
                storeFile = file(storeFilePath)
                storePassword = storePasswordVal
            }
        }
    }

    buildTypes {
        release {
            val keyAliasVal = keystoreProperties.getProperty("keyAlias")
            val storeFilePath = keystoreProperties.getProperty("storeFile")
            if (!keyAliasVal.isNullOrEmpty() && !storeFilePath.isNullOrEmpty() && file(storeFilePath).exists()) {
                signingConfig = signingConfigs.getByName("release")
            } else {
                // Strict production rule: Never silently fall back to debug signing for release.
                // An unsigned release artifact is produced until secure production keystore is provisioned.
                signingConfig = null
            }
        }
    }
}

kotlin {
    compilerOptions {
        jvmTarget = org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17
    }
}

flutter {
    source = "../.."
}
