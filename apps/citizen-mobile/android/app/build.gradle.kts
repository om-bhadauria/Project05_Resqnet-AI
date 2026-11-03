plugins {
    id("com.android.application")
    id("kotlin-android")
    // The Flutter Gradle Plugin must be applied after the Android and Kotlin Gradle plugins.
    id("dev.flutter.flutter-gradle-plugin")
}

android {
    namespace = "com.resqnet.citizen"
    compileSdk = flutter.compileSdkVersion
    ndkVersion = flutter.ndkVersion

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_11
        targetCompatibility = JavaVersion.VERSION_11
    }

    kotlinOptions {
        jvmTarget = JavaVersion.VERSION_11.toString()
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

    buildTypes {
        release {
            // TODO: Add your own signing config for the release build.
            // Signing with the debug keys for now, so `flutter run --release` works.
            signingConfig = signingConfigs.getByName("debug")
        }
    }
}

flutter {
    source = "../.."
}
