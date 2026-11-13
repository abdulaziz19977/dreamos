# Angular (standalone components, TypeScript)
tags: angular, angularjs, angular js, rxjs, typescript frontend
detect: angular.json
tools: node, npm
scaffold: npx @angular/cli@latest new {name} --routing --style=scss --ssr=false --skip-git
verify: npm run lint --if-present && npm run build

## Structure
- src/app/app.config.ts (providers: router, HttpClient with interceptors), app.routes.ts (lazy routes with loadComponent), src/app/features/<feature>/ (pages, components, services), src/app/core/ (auth, interceptors, guards), src/app/shared/ (UI pieces, pipes).
- Standalone components (no NgModules in new code); signals for local state; RxJS for streams/HTTP; reactive forms with validators.

## Conventions
- Services are @Injectable({providedIn:'root'}); components stay thin (no HTTP in components).
- HTTP: one interceptor adds the auth token, another maps errors to a toast; environment.ts for API URL (no secrets).
- Change detection: OnPush for list/table components; trackBy (or @for track) on lists.
- Templates: new control flow (@if/@for/@switch); async pipe instead of manual subscribe; unsubscribe with takeUntilDestroyed.

## Testing & verify
- Unit: Jasmine/Karma or Jest (whatever the project has) — `ng test --watch=false`. E2E: Playwright/Cypress.
- `ng build` must pass with strict templates.

## Gotchas
- Memory leaks from subscriptions without teardown.
- Forgetting provideHttpClient() / provideRouter() in app.config → runtime injector errors.
- Deep imports between features → circular deps; go through shared/ or core/.
