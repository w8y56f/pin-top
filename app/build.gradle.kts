plugins {
    id("com.android.application")
}

fun gitOutput(vararg args: String): String = providers.exec {
    workingDir(rootProject.projectDir)
    commandLine("git", *args)
    isIgnoreExitValue = true
}.standardOutput.asText.get().trim()

val origin = gitOutput("remote", "get-url", "origin")
val updateRepo = Regex("(?:https://github.com/|git@github.com:)([^/]+/[^/]+?)(?:\\.git)?$")
    .matchEntire(origin)?.groupValues?.get(1) ?: error("Unsupported GitHub origin: $origin")
val revision = gitOutput("rev-parse", "--short=7", "HEAD").ifEmpty { "uncommitted" }
val dirty = gitOutput("status", "--porcelain").isNotEmpty()

android {
    namespace = "com.stone.pintop"
    compileSdk = 35

    defaultConfig {
        applicationId = "com.stone.pintop"
        minSdk = 30
        targetSdk = 35
        buildConfigField("String", "REVISION", "\"$revision\"")
        buildConfigField("boolean", "DIRTY", dirty.toString())
        buildConfigField("String", "UPDATE_REPO", "\"$updateRepo\"")
        versionCode = 2
        versionName = "1.0.0"
        testInstrumentationRunner = "com.stone.pintop.PinInstrumentation"
    }

    buildFeatures {
        buildConfig = true
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_11
        targetCompatibility = JavaVersion.VERSION_11
    }
}

dependencies {
    testImplementation("junit:junit:4.13.2")
    testImplementation("org.json:json:20240303")
}
