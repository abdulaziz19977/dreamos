# Kotlin (Android Jetpack Compose / Ktor backend)
tags: kotlin, android, jetpack compose, android app, ktor, kotlin backend, kotlin multiplatform
detect: build.gradle.kts,settings.gradle.kts
tools: java
scaffold: (Android Studio → New Project → Empty Activity (Compose)); backend: https://start.ktor.io
verify: ./gradlew test && ./gradlew assembleDebug

## Structure (Android)
- app/src/main/java/<pkg>/: ui/<feature>/ (Screen composable + ViewModel + UiState), data/ (repositories, Retrofit/Ktor client, Room DAO), domain/ (use cases, models), di/ (Hilt modules).
- MVVM + unidirectional data flow: ViewModel exposes StateFlow<UiState>; Screen collects with collectAsStateWithLifecycle.
- Navigation Compose; Room for offline cache; DataStore for settings; WorkManager for background sync.

## Conventions
- Material 3 theme with brand colours + typography; dark mode; Bangla strings in res/values-bn/strings.xml (no hard-coded text).
- Coroutines: viewModelScope, Dispatchers.IO for I/O, no GlobalScope; errors to UiState (not crashes).
- Release: signing key owned by the owner (keystore never committed), minify + shrink resources, versionCode bump.

## Testing & verify
- JUnit + kotlinx-coroutines-test + Turbine for ViewModels; Compose UI tests for key screens. Needs Android SDK on the PC for assembleDebug.

## Gotchas
- Recomposition loops from creating objects in composables → remember{} / stable classes.
- Network on main thread → crash; configuration changes → keep state in ViewModel.
