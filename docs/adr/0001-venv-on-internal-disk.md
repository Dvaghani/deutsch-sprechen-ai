# 0001: Python venv and uv cache on the internal disk

Status: accepted

## Context

The repository lives on an external drive formatted as exFAT. exFAT has no symlinks (creating one
fails with EPERM). A Python virtualenv needs a symlink to the interpreter, and uv's cache also
uses symlinks. Tested on this machine: `uv venv` fails, and `python -m venv --copies` fails too.
uv's own cache directory on the drive fails the same way when it downloads wheels.

## Options considered

1. **Venv and uv cache on the internal disk**, everything else on the external drive. The venv
   path is set through `UV_PROJECT_ENVIRONMENT`, the cache through `UV_CACHE_DIR`.
2. **An ext4 loop image on the external drive**, mounted with `udisksctl`, holding the repo or
   the venv. Everything stays on one drive, but it needs a mount step before every session and
   a fixed-size image file.

## Decision

Option 1. The Makefile exports `UV_PROJECT_ENVIRONMENT=$HOME/.cache/german-tutor/venv`,
`UV_CACHE_DIR=$HOME/.cache/german-tutor/uv` and `UV_LINK_MODE=copy`; `scripts/env.sh` sets the same
variables for manual use. The npm cache stays on the drive, and `frontend/.npmrc` sets
`bin-links=false` so `node_modules` needs no symlinks.

## Consequences

- No mount step and no extra moving parts; `make` works from a fresh shell.
- The venv (a few hundred MB, more once ML libraries arrive) uses internal disk space.
- The venv is not portable with the drive: on another machine run `make setup` again.
- Running `uv run` by hand without `source scripts/env.sh` would create a `.venv` in the repo
  and fail on exFAT.
- npm scripts cannot call tools by bare name; they use explicit `node ./node_modules/...` paths.
