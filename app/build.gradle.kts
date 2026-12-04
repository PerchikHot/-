import java.util.Properties

plugins { id("com.android.application"); id("org.jetbrains.kotlin.android") }
val novaNext = providers.gradleProperty("novaNewSigning").orNull == "true"
val novaNextVersion = if (novaNext) Properties().apply {
    rootProject.file("nova-next-version.properties").inputStream().use { load(it) }
} else null
android { namespace = "com.perchikhot.novagame"; compileSdk = 35
 defaultConfig { applicationId = "com.perchikhot.novagame"; minSdk = 26; targetSdk = 35; versionCode = 57; versionName = "0.11.34" }
 defaultConfig {
     manifestPlaceholders["novaAppLabel"] = if (novaNext) "NOVA GAME NEXT" else "NOVA GAME"
     novaNextVersion?.let {
         applicationId = "com.perchikhot.novagame.next"
         versionCode = it.getProperty("versionCode").toInt().also { code -> require(code in 1..2_100_000_000) }
         versionName = it.getProperty("versionName").also { name ->
             require(Regex("[0-9]+[.][0-9]+[.][0-9]+").matches(name))
         }
     }
 }
 compileOptions { sourceCompatibility = JavaVersion.VERSION_17; targetCompatibility = JavaVersion.VERSION_17 }
 kotlinOptions { jvmTarget = "17" }
}

dependencies { testImplementation("junit:junit:4.13.2") }
