#!/usr/bin/env bash
# analyze_safe.sh -- Safe wrapper for analyze_competitor.py
# This is the ONLY valid entry point for competitor analysis.
# Agents MUST call this script -- never analyze_competitor.py directly.
#
# Enforces:
#   1. Slack context required (SLACK_CHANNEL_ID + SLACK_THREAD_TS)
#   2. Limit cap (max 25, default 10)
#   3. Safe .env loading for required credentials
#   4. Sets ANALYZE_SAFE=1 env var (analyze_competitor.py hard-rejects without it)

set -euo pipefail

SCRIPT_PATH="$0"
SKILL_DIR="${SCRIPT_PATH%/scripts/*}"
SCRIPT_DIR="${SKILL_DIR}/scripts"
SKILL_ROOT="${SKILL_DIR%/*}"
PROFILE_ROOT="${SKILL_ROOT%/*}"
ANALYZE_PY="$SCRIPT_DIR/analyze_competitor.py"

# --- Gate 1: Slack context required (interactive-only tool) ---
if [[ -z "${SLACK_CHANNEL_ID:-}" ]]; then
    echo "ERROR: SLACK_CHANNEL_ID is required." >&2
    echo "Competitor analysis cannot run without Slack context." >&2
    exit 1
fi
if [[ -z "${SLACK_THREAD_TS:-}" ]]; then
    echo "ERROR: SLACK_THREAD_TS is required." >&2
    echo "Competitor analysis cannot run without thread context." >&2
    exit 1
fi

# --- Gate 2: Limit cap (prevent runaway Gemini spend) ---
# If --limit is specified, cap at 25. Script default is 10.
ARGS=()
NEXT_IS_LIMIT=false
for arg in "$@"; do
    if [[ "$NEXT_IS_LIMIT" == "true" ]]; then
        NEXT_IS_LIMIT=false
        if [[ "$arg" -gt 25 ]] 2>/dev/null; then
            echo "WARNING: --limit $arg exceeds cap of 25. Capping to 25." >&2
            ARGS+=("25")
        else
            ARGS+=("$arg")
        fi
        continue
    fi
    if [[ "$arg" == "--limit" ]]; then
        NEXT_IS_LIMIT=true
    fi
    ARGS+=("$arg")
done

# --- Gate 3: Safe .env loading ---
if [[ -f "$PROFILE_ROOT/.env" ]]; then
    while IFS='=' read -r key value; do
        # Skip comments and empty lines
        [[ -z "$key" || "$key" == \#* ]] && continue
        key="${key%%[[:space:]]*}"
        value="${value#[[:space:]]}"
        value="${value%[[:space:]]}"
        value="${value#\"}"
        value="${value%\"}"
        case "$key" in
            GEMINI_API_KEY|GOOGLE_APPLICATION_CREDENTIALS|GOOGLE_CLOUD_PROJECT|SLACK_BOT_TOKEN)
                [[ -z "${!key:-}" ]] && export "$key=$value"
                ;;
        esac
    done < "$PROFILE_ROOT/.env"
fi

# --- Gate 4: Set safe env var and run ---
export ANALYZE_SAFE=1
exec uv run --no-sync "$ANALYZE_PY" "${ARGS[@]}"
