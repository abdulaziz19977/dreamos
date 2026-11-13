# UI/UX standard (DreamLance) — screens that feel premium and are easy for low-tech users
tags: ui, ux, design, dashboard, admin panel, user interface, frontend, screens, forms, tables, mobile ui, design system, accessibility

## Design system first
- Tokens before screens: brand colour + neutral greys (ink, muted, line, background tiers), success/warning/danger, radius (12–18px cards), shadow (soft, 2 levels), spacing scale 4/8/12/16/24/32/48, type scale (14/16/18/22/28/36), one display font + one body font (Bangla: Hind Siliguri / Noto Sans Bengali).
- If the project has no design system, use the DreamLance UI kit (dreamlance-ui.css) or equivalent tokens in Tailwind/theme files; never ad-hoc colours per screen.

## Layout
- Admin/SaaS: left sidebar (icons + labels, grouped, collapsible on mobile), top bar (search, notifications, profile), content max-width ~1280px, page header (title + short help + primary action on the right).
- Sections and cards never touch: ≥ 16px gap between cards, ≥ 24px between sections; consistent padding inside cards (20–24px).
- Mobile first: works at 360px; tables become cards or scroll horizontally inside their box (never the page); bottom actions within thumb reach.

## Components & states
- Every data view has loading (skeletons), empty (illustration/icon + one sentence + main action), error (plain message + retry) and success (toast) states.
- Buttons: one primary per screen, clear verbs ("Order save koro", not "Submit"); destructive actions red + confirm with what will be lost; disable while saving with spinner.
- Forms: label above field, helpful placeholder, inline validation on blur, error text under the field, keep user input on error, Bangla digits accepted for phone/amount, autosave or "unsaved changes" warning for long forms.
- Tables: sticky header, sortable columns, search + filters, pagination, row actions in a menu, bulk actions, export CSV/Excel; numbers right-aligned, money formatted (৳ 1,250).
- Dashboards: 4–6 KPI cards with change vs last period, one main chart, recent activity, "what to do next" list.
- Feedback: toasts for success, inline for errors, never alert(); progress for long jobs.

## UX rules
- Low-tech users: plain words (Bangla first where users are Bangladeshi), icons with labels, help text on every page, no jargon, undo where possible.
- Keyboard + screen reader: focus visible, labels, aria for icons, contrast ≥ 4.5:1, touch targets ≥ 44px.
- Speed feels: optimistic updates for small actions, skeletons, debounce search, paginate.
- Consistency: same action in the same place on every page; same words for the same thing.
- Before building a redesign of an existing product, produce a mockup/screenshot and get confirmation.

## Review checklist (do it with screenshots at 1440, 768 and 390 px)
- Hierarchy clear in 3 seconds? Spacing even, nothing touching? Text readable (size, contrast, Bangla line-height)? All states present? Mobile layout without sideways scroll? Console free of errors?
