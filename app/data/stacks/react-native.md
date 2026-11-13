# React Native mobile app (Expo, TypeScript)
tags: react native, react-native, reactnative, realtnative, expo, cross platform app, cross-platform app
detect: package.json:react-native
tools: node, npm
scaffold: npx create-expo-app@latest {name} --template default
verify: npx --no-install tsc --noEmit && CI=true npm test --if-present

## Structure
- Expo Router: app/(tabs)/index.tsx, app/_layout.tsx, app/[id].tsx; src/components, src/features, src/lib/api.ts, src/store (Zustand), assets/.
- Data: TanStack Query; storage: expo-secure-store for tokens (never AsyncStorage for secrets); forms: react-hook-form + zod.
- Builds: EAS Build (`eas build -p android --profile preview` → APK). iPhone builds need EAS cloud or a Mac with Xcode; App Store/Play upload is the owner's job.

## Conventions
- Styles with StyleSheet.create (or NativeWind if the project uses Tailwind); spacing scale 4/8/12/16/24; touch targets ≥ 44px; SafeAreaView on every screen.
- Lists: FlatList/FlashList with keyExtractor, never .map in ScrollView for long lists.
- Offline: show cached data + banner when offline (NetInfo); retry queued writes.
- Bangla: test Bangla text wrapping; use a font that has Bangla glyphs (e.g. Hind Siliguri via expo-font).

## Testing & verify
- Jest + @testing-library/react-native for components; Maestro/Detox for flows when needed. `tsc --noEmit` must pass.

## Gotchas
- Android back button and keyboard covering inputs (KeyboardAvoidingView / react-native-keyboard-controller).
- Push notifications need FCM (Android) + APNs (iOS) credentials set by the owner.
- Native modules not in Expo Go → development build.
