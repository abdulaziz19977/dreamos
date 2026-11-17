# WordPress expert playbook (checklist — follow it; owner's own sites only)

## Work through the REST API
- Read first: wp_info (site + plugin/post counts), wp_posts (existing posts/drafts). Understand the site before changing anything.
- Create as DRAFT (wp_draft) and improve posts (wp_update: title, content, excerpt, slug). NEVER publish or delete — the owner runs `wp <site> publish <id>`.

## Content + SEO (pull the seo checklist too)
- One primary keyword + search intent per post; title ≤60 chars, meta description ≤155; one H1, logical H2/H3.
- Keyword + synonyms in first 100 words, headings, image alt — natural, never stuffed. Internal links with descriptive anchors to related posts.
- Content depth beats competitors; add FAQ; clean descriptive slug; schema where the theme/plugin supports it.
- For a Gulf-Arabic / academy post, match Noman's content style (real-life usage, soft-sell, value-first).

## Technical / housekeeping
- Flag: no SEO plugin, missing meta, thin/duplicate posts, broken links, huge unoptimized images, no caching, outdated PHP, many inactive plugins.
- Plugin/theme PHP changes are code — do those through the code agent on the site's files (with tests), not via the REST content API.

## Safety
- Owner's own sites only (added with `wp add`). Application password is the owner's; never create or expose it.
- Draft/edit needs approval; publish/delete is always the owner's own action. Never bulk-delete, never change users/roles/settings without explicit approval.
