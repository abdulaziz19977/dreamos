# Supabase (PostgreSQL + Auth + Storage + Realtime)
tags: supabase, firebase alternative, row level security, rls, supabase auth, edge functions, realtime
detect: supabase/config.toml
tools: supabase
scaffold: npx supabase init && npx supabase start
verify:

## Structure
- supabase/migrations/*.sql (all schema + RLS policies as code), supabase/functions/<name>/index.ts (Edge Functions, Deno), seed.sql; app uses @supabase/supabase-js (web/React Native) or the Dart/Swift/Kotlin SDKs.
- Typed client: `supabase gen types typescript` → src/types/supabase.ts.

## Security (most important)
- Turn ON Row Level Security on every table; write policies per role (auth.uid() = owner_id; tenant membership table for SaaS). A table without RLS is public to anyone with the anon key.
- anon key may be in the app; the service_role key NEVER in frontend/mobile code — only in Edge Functions/servers.
- Storage buckets private by default with policies; signed URLs for downloads.
- Validate input in Edge Functions; rate-limit sensitive functions.

## Performance
- Indexes for every column used in RLS policies and filters; use select('col1,col2') not '*'; pagination with range(); realtime only on tables that need it.
- Use the pooler connection string (port 6543) from serverless functions.

## Gotchas
- RLS policies that query other tables can be slow and recursive — use security definer functions carefully.
- Local (`supabase start`) needs Docker.
