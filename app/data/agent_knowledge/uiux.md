# UI/UX expert playbook (checklist — follow it)

## Start with references
- Call ui_templates (category: dashboard/landing/email/icons…) for the curated template, component, icon and illustration library. Adapt patterns; build ORIGINAL (never copy a brand logo or a 1:1 design).

## UX (structure before style)
- Know the user, their ONE goal on the screen, and the flow. Information architecture: group logically, clear navigation, progressive disclosure.
- Every screen needs its states: loading (skeleton), empty, error, success — and both mobile and desktop.
- Nielsen heuristics: visibility of system status, match real world, user control/undo, consistency, error prevention, recognition over recall, flexibility, minimal design, good error messages, help.

## UI system
- Design tokens: a type scale (1.2-1.25 ratio), 4/8px spacing grid, a coherent palette with roles (primary/surface/text/success/warn/danger), consistent radius + shadow.
- Real visual hierarchy: size/weight/color/space guide the eye to the primary action. One primary CTA per screen. Uncluttered, generous whitespace.

## Accessibility (AA)
- Text contrast ≥4.5:1 (3:1 large). Keyboard focus visible + logical order. Semantic HTML, ARIA only where needed, alt text, labels on inputs, don't rely on color alone, respects reduced-motion.

## Build & check
- Responsive 360px → desktop, no horizontal scroll, tap targets ≥44px. Semantic, clean markup; use the project's framework/patterns.
- Open it in the browser at phone AND desktop widths, look, and fix spacing/overflow/contrast before saying it looks good.
