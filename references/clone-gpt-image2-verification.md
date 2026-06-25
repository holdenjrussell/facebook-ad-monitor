# Clone workflow verification with GPT Image 2

Use this reference when changing the competitor clone pipeline, Hermes image generation defaults, or ad-generation backends.

## Durable invariants

- Competitor clone execution should use the same default backend as the ad generation umbrella: Hermes `openai-codex` with `gpt-image-2-high`.
- The primary GPT Image 2 path uses the user's existing ChatGPT/Codex OAuth subscription, not an `OPENAI_API_KEY` billing path.
- Reference images must remain explicit image inputs end-to-end:
  - source competitor creative
  - selected product or lifestyle image(s)
  - brand logo
  - generated 1:1 consistency reference for 9:16 and 16:9 follow-on variants
- Do not rely on prompt text alone to describe references. Verify backend request construction receives image parts.

## Verification recipe

1. Confirm Hermes image defaults:

```bash
cd ~/.hermes/hermes-agent
venv/bin/python - <<'PY'
from hermes_cli.plugins import _ensure_plugins_discovered
from agent.image_gen_registry import get_active_provider
from hermes_cli.config import load_config
_ensure_plugins_discovered(force=True)
p = get_active_provider()
print(load_config().get('image_gen'))
print(p.name, p.is_available(), p.default_model())
PY
```

Expected: provider `openai-codex`, available `True`, model/default `gpt-image-2-high`.

2. Run one real clone through the safe wrapper:

```bash
bash ~/.hermes/skills/ad-library-dl/scripts/clone_safe.sh init --brand "<BrandDir>" --top 1 --type statics
bash ~/.hermes/skills/ad-library-dl/scripts/clone_safe.sh show-ad --session <ID> --index 0
bash ~/.hermes/skills/ad-library-dl/scripts/clone_safe.sh set-product --session <ID> --index 0 --product "<Product>"
bash ~/.hermes/skills/ad-library-dl/scripts/clone_safe.sh copy-gen --session <ID> --index 0
bash ~/.hermes/skills/ad-library-dl/scripts/clone_safe.sh set-copy --session <ID> --index 0 --choice 1
bash ~/.hermes/skills/ad-library-dl/scripts/clone_safe.sh plan --session <ID> --index 0
bash ~/.hermes/skills/ad-library-dl/scripts/clone_safe.sh execute --session <ID> --index 0
bash ~/.hermes/skills/ad-library-dl/scripts/clone_safe.sh session-status --session <ID>
```

3. Inspect the output directory manifest and dimensions:

```bash
python - <<'PY'
import json, pathlib, sys
manifest = pathlib.Path(sys.argv[1])
data = json.loads(manifest.read_text())
print(data)
for p in manifest.parent.glob('*.png'):
    print(p)
PY /path/to/manifest.json
file /path/to/output/*.png
```

Expected: three PNGs, all succeeded; typical GPT Image 2 high dimensions are 1024x1024, 1024x1536, and 1536x1024.

## Known-good regression example

A May 2026 test cloned a Bedsure Home static ad into CGK Linens 4-piece sheet set variants. The manifest reported 3 succeeded / 0 failed and produced:

- 1:1: 1024x1024
- 9:16: 1024x1536
- 16:9: 1536x1024

Reference chain verified:

1. competitor source ad
2. CGK logo
3. generated 1:1 image reused as the consistency reference for 9:16 and 16:9

## Pitfalls to guard against

- Clone execution is two-phase: `plan` writes the generation plan; `execute` reads it and calls the ad generator. Do not bypass `clone_safe.sh execute` for normal clone work.
- Hermes skills live under `~/.hermes/skills/<skill>`. Any script-to-script call should derive paths from its own location instead of hardcoding migration namespaces.
- `uv run` environments may not see Hermes' installed provider/auth modules. For the actual GPT Image 2 provider call, subprocess into `~/.hermes/hermes-agent/venv/bin/python` or honor `HERMES_PYTHON` / `HERMES_AGENT_DIR`.
