# Competitor clone image generation backend notes

When competitor ad cloning produces image briefs or calls the ad generation pipeline, preserve references and backend defaults from the ad image generation umbrella.

## Current class-level rule

Use the ad generation skill's backend defaults:

- primary: GPT Image 2 via Hermes `openai-codex`
- tier: `gpt-image-2-high`
- fallback: Vertex Gemini
- auth: existing ChatGPT/Codex OAuth subscription, not `OPENAI_API_KEY`

See `nano-banana-pro/references/gpt-image-2-high-backend.md` for the backend implementation details.

## Reference preservation

For clone workflows, competitor source creative(s), selected product image(s), generated 1:1 consistency refs, and brand logos are all reference images. They must be passed into generation explicitly, not just described in text.

CLI invariant:

```bash
clone_safe.sh execute ...
# eventually calls generate_image.py / ad generation with:
--input-image <competitor-ad>
--input-image <product-or-logo>
```

If adding a new backend or fallback, verify that all reference images still arrive at the backend request. GPT Image 2 expects Responses API `input_image` parts; Gemini expects `inline_data` parts.
