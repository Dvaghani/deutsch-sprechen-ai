# Source this file (`source scripts/env.sh`) before using `uv run` by hand.
# Mirrors the defaults in the Makefile. Values already set in the environment win.
_gt_root="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")/.." && pwd)"
export UV_PROJECT_ENVIRONMENT="${UV_PROJECT_ENVIRONMENT:-$HOME/.cache/german-tutor/venv}"
export UV_CACHE_DIR="${UV_CACHE_DIR:-$HOME/.cache/german-tutor/uv}"
export UV_LINK_MODE="${UV_LINK_MODE:-copy}"
export npm_config_cache="${npm_config_cache:-$_gt_root/.cache/npm}"
export HF_HOME="${HF_HOME:-$_gt_root/.cache/huggingface}"
unset _gt_root
