# Vue 3 (Vite + TypeScript, Composition API)
tags: vue, vuejs, vue js, vua js, vue3, nuxt, pinia, composition api
detect: package.json:vue
tools: node, npm
scaffold: npm create vue@latest {name} -- --typescript --router --pinia --vitest --eslint
verify: npm run lint --if-present && CI=true npm run test:unit --if-present -- --run && npm run build

## Structure
- src/main.ts, src/router/index.ts (lazy routes), src/stores/* (Pinia), src/views/* (pages), src/components/*, src/composables/useX.ts (reusable logic), src/services/api.ts (fetch/axios wrapper).
- `<script setup lang="ts">` everywhere; props/emits typed with defineProps/defineEmits.
- Nuxt 3 when SEO/SSR is needed (pages/, server/api/, useFetch).

## Conventions
- Pinia stores per domain (auth, cart…), actions do API calls, components call actions.
- v-for always with :key = stable id; never v-if and v-for on the same element.
- Forms: vee-validate + zod (or simple computed validation); disable submit while saving.
- Env: VITE_* only (public). Loading/empty/error states on every data view.

## Testing & verify
- Vitest + @vue/test-utils; Playwright for flows. `npm run build` (vue-tsc type check) must pass.

## Gotchas
- Destructuring reactive() loses reactivity → use toRefs or storeToRefs (Pinia).
- Mutating props → emit an event instead.
- watch with objects needs { deep: true } or a getter.
