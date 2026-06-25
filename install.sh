#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INSTALL_CODEX=false
INSTALL_HERMES=false
INSTALL_CLI=true

usage() {
  cat <<'EOF'
Usage: ./install.sh [--all] [--codex] [--hermes] [--no-cli]

Installs the facebook-ad-monitor CLI from this clone and copies the
facebook-ad-monitor skill into Codex and/or Hermes skill directories.

Options:
  --all       Install CLI plus Codex and Hermes skills
  --codex     Copy skill to ${CODEX_HOME:-~/.codex}/skills
  --hermes    Copy skill to ${HERMES_PROFILE_ROOT:-~/.hermes}/skills
  --no-cli    Skip CLI virtualenv/shim install
EOF
}

if [[ $# -eq 0 ]]; then
  INSTALL_CODEX=true
  INSTALL_HERMES=true
fi

while [[ $# -gt 0 ]]; do
  case "$1" in
    --all)
      INSTALL_CODEX=true
      INSTALL_HERMES=true
      ;;
    --codex)
      INSTALL_CODEX=true
      ;;
    --hermes)
      INSTALL_HERMES=true
      ;;
    --no-cli)
      INSTALL_CLI=false
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      usage >&2
      exit 2
      ;;
  esac
  shift
done

copy_skill() {
  local target_root="$1"
  local target="$target_root/facebook-ad-monitor"
  mkdir -p "$target_root"
  rm -rf "$target"
  cp -R "$ROOT/skills/facebook-ad-monitor" "$target"
  printf 'Installed skill: %s\n' "$target"
}

if [[ "$INSTALL_CLI" == "true" ]]; then
  python3 -m venv "$ROOT/.venv"
  "$ROOT/.venv/bin/python" -m pip install --upgrade pip >/dev/null
  "$ROOT/.venv/bin/python" -m pip install -e "$ROOT" >/dev/null
  mkdir -p "$HOME/.local/bin"
  ln -sf "$ROOT/.venv/bin/facebook-ad-monitor" "$HOME/.local/bin/facebook-ad-monitor"
  printf 'Installed CLI shim: %s\n' "$HOME/.local/bin/facebook-ad-monitor"
fi

if [[ "$INSTALL_CODEX" == "true" ]]; then
  CODEX_ROOT="${CODEX_HOME:-$HOME/.codex}"
  copy_skill "$CODEX_ROOT/skills"
fi

if [[ "$INSTALL_HERMES" == "true" ]]; then
  HERMES_ROOT="${HERMES_PROFILE_ROOT:-$HOME/.hermes}"
  copy_skill "$HERMES_ROOT/skills"
fi

cat <<EOF

Next:
  1. cp .env.example .env
  2. Fill credentials in .env or host environment.
  3. facebook-ad-monitor run --config config/example.brand.yaml --dry-run
EOF
