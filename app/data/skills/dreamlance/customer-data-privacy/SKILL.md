---
name: customer-data-privacy
description: Protect customer and business data when using AI models: what may be sent to free cloud models, how to mask phone numbers, addresses, payment and login details, and what must stay local. Use when a task involves customer messages, orders, invoices, student/parent data, API keys or passwords.
---
# Customer data privacy (DreamLance IT playbook)

## Never send to any cloud AI (mask or keep local)
- Passwords, API keys, tokens, OTP codes, `.env` contents, SSH keys.
- Card numbers, bank account numbers, NID/passport numbers, full bKash/Nagad numbers with PIN-type info.
- Full customer address + phone + name together.
- Student or parent personal data (school/madrasa systems), health information.

## Mask before sending (replace, then work, then restore by hand)
- Phone → `[PHONE-1]`, email → `[EMAIL-1]`, name → `[CUSTOMER-1]`, address → `[ADDRESS-1]`, order/transaction ID → keep only the last 4 characters.
- Keep a private mapping table in the user's own file, never in the prompt.

## Where each job should run
- Free cloud models (Gemini free tier, Groq, OpenRouter free): public content, product copy, SEO, code that has no secrets, generic questions. Free tiers may use prompts to improve their models.
- Local model (Ollama on the user's PC): anything with customer data, when masking is not possible.
- Paid API with a no-training setting: only if the owner has checked the provider's terms.

## Rules for the assistant
- If a message contains secrets or customer details and the user asks for AI help, mask first and say what was masked.
- If a task cannot be done without real data, say so and suggest the local model or doing that step by hand.
- Never ask the user to paste passwords or API keys into chat. They enter keys themselves in the app's settings.
- Never store customer data in notes, logs or the memory file.
