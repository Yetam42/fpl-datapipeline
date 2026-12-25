plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.compose)
    alias(libs.plugins.chaquopy)
}

val fplPythonDir = layout.buildDirectory.dir("generated/fpl_python")
val fplAssetsDir = layout.buildDirectory.dir("generated/fpl_assets")

// Kopiert ausschliesslich den mobilen FPL-Core (keine .env, kein fpl_auth.py, kein app.py,
// keine Genie-Setup-/Backup-Dateien) aus den Pipeline-Ordnern in die Build-Outputs.
val syncPythonCore = tasks.register<Copy>("syncPythonCore") {
    group = "fpl"
    description = "Kopiert den mobilen Python-Core (shared + Bronze-Fetch + checks/briefing) nach build/generated/fpl_python."

    from(rootProject.file("../shared")) {
        exclude("**/__pycache__")
        into("shared")
    }
    from(rootProject.file("../01_bronze/fetch_fpl_bronze.py"))
    from(rootProject.file("../05_agent/checks.py"))
    from(rootProject.file("../05_agent/briefing_agent.py"))

    into(fplPythonDir)
}

val syncFplSkills = tasks.register<Copy>("syncFplSkills") {
    group = "fpl"
    description = "Kopiert 05_agent/skills als Android-Assets nach build/generated/fpl_assets/skills."

    from(rootProject.file("../05_agent/skills")) {
        exclude("**/__pycache__")
    }
    into(fplAssetsDir.map { it.dir("skills") })
}

tasks.named("preBuild") {
    dependsOn(syncPythonCore, syncFplSkills)
}

// AGP-Task-Validierung: Merge-Tasks, die die generierten Verzeichnisse lesen,
// brauchen eine explizite Abhaengigkeit auf die Sync-Tasks.
tasks.configureEach {
    if (name.endsWith("PythonSources") || (name.startsWith("merge") && name.endsWith("Assets"))) {
        dependsOn(syncPythonCore, syncFplSkills)
    }
}

android {
    namespace = "com.example.fpl_android_app"
    compileSdk {
        version = release(37)
    }

    defaultConfig {
        applicationId = "com.example.fpl_android_app"
        minSdk = 25
        targetSdk = 37
        versionCode = 1
        versionName = "1.0"

        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"

        ndk {
            // APK-Groesse: nur arm64-v8a (Devices) + x86_64 (Emulator)
            abiFilters += listOf("arm64-v8a", "x86_64")
        }
    }

    sourceSets {
        getByName("main") {
            // AGP 9: keine Provider im SourceSet - statischer Pfad, Task-Abhaengigkeit
            // wird ueber preBuild dependsOn (siehe oben) hergestellt.
            assets.srcDir("build/generated/fpl_assets")
        }
    }

    buildTypes {
        release {
            optimization {
                enable = true
                packageScope = setOf("androidx.**", "kotlin.**", "kotlinx.**")
            }
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_11
        targetCompatibility = JavaVersion.VERSION_11
    }
    buildFeatures {
        compose = true
    }
}

chaquopy {
    defaultConfig {
        // 3.14 = Minor-Version des lokalen buildPython (python3 3.14.x);
        // Chaquopy 17.2 unterstuetzt 3.10-3.15.
        version = "3.14"
        pip {
            install("requests")
        }
    }
    sourceSets {
        getByName("main") {
            // Generierter mobiler Core (siehe syncPythonCore) zusaetzlich zu src/main/python.
            srcDir("build/generated/fpl_python")
        }
    }
}

dependencies {
    implementation(platform(libs.androidx.compose.bom))
    implementation(libs.androidx.activity.compose)
    implementation(libs.androidx.compose.material3)
    implementation(libs.androidx.compose.ui)
    implementation(libs.androidx.compose.ui.graphics)
    implementation(libs.androidx.compose.ui.tooling.preview)
    implementation(libs.androidx.core.ktx)
    implementation(libs.androidx.lifecycle.runtime.ktx)
    testImplementation(libs.junit)
    androidTestImplementation(platform(libs.androidx.compose.bom))
    androidTestImplementation(libs.androidx.compose.ui.test.junit4)
    androidTestImplementation(libs.androidx.espresso.core)
    androidTestImplementation(libs.androidx.junit)
    debugImplementation(libs.androidx.compose.ui.test.manifest)
    debugImplementation(libs.androidx.compose.ui.tooling)
}