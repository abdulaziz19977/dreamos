# Swift (iOS / macOS app with SwiftUI)
tags: swift, swiftui, ios, iphone app, ipad, macos app, xcode
detect: Package.swift,*.xcodeproj
tools: swift
scaffold: (Xcode → New Project → App, SwiftUI) or swift package init --type executable
verify: swift build && swift test

## Structure
- App/<Name>App.swift (entry), Features/<Feature>/ (View + ViewModel + Models), Services/ (APIClient with async/await, KeychainStore), Resources/ (Assets, Localizable.strings incl. bn).
- MVVM: @Observable (iOS 17+) or ObservableObject ViewModels; views stay declarative; NavigationStack for navigation.
- Persistence: SwiftData (iOS 17+) or Core Data; secrets/tokens in Keychain only.

## Conventions
- async/await + structured concurrency; @MainActor for UI state; errors shown in the UI, not ignored.
- Accessibility: Dynamic Type, VoiceOver labels, 44pt touch targets; dark mode.
- Codable models for API JSON; one APIClient with base URL from config.

## Testing & verify
- XCTest / Swift Testing for ViewModels and services; UI tests for main flow.
- IMPORTANT: iPhone/iPad apps build only on macOS with Xcode (or a cloud Mac CI like Codemagic/Xcode Cloud). On Linux/Windows only pure Swift packages can build — say this clearly instead of pretending.

## Gotchas
- Updating @Published/@Observable state off the main actor → runtime warnings/crashes.
- App Store review: privacy manifest, permission strings in Info.plist, sign-in with Apple if other social logins exist.
