plugins { id("com.android.application"); id("org.jetbrains.kotlin.android") }
android { namespace = "com.perchikhot.novagame"; compileSdk = 35
 defaultConfig { applicationId = "com.perchikhot.novagame"; minSdk = 26; targetSdk = 35; versionCode = 57; versionName = "0.11.34" }
 val sideBySide = providers.gradleProperty("novaSideBySide").orNull == "true"
 defaultConfig { resValue("string", "nova_app_label", "NOVA GAME") }
 buildTypes {
     getByName("debug") {
         if (sideBySide) {
             applicationIdSuffix = ".missioncheckpointtest"
             resValue("string", "nova_app_label", "NOVA GAME (сохранение)")
         }
     }
 }
 compileOptions { sourceCompatibility = JavaVersion.VERSION_17; targetCompatibility = JavaVersion.VERSION_17 }
 kotlinOptions { jvmTarget = "17" }
}

dependencies {
    testImplementation("junit:junit:4.13.2")
    testImplementation("org.robolectric:robolectric:4.14.1")
}

tasks.withType<org.gradle.api.tasks.testing.Test>().configureEach {
    systemProperty("robolectric.dependency.repo.url", "https://repo.maven.apache.org/maven2")
}
