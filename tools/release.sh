#!/usr/bin/env bash
set -euo pipefail

source_sha="${1:?Pass the exact source commit}"
destination="${2:?Pass a new output directory}"
[[ "$(git rev-parse HEAD)" == "$source_sha" ]]
[[ -z "$(git status --porcelain --untracked-files=all)" ]]
test ! -e "$destination"
mkdir -p "$destination"
destination="$(cd "$destination" && pwd)"
scratch="$(mktemp -d)"
trap 'rm -rf "$scratch"' EXIT
export UV_CACHE_DIR="${UV_CACHE_DIR:-$scratch/uv-cache}"
export UV_PYTHON_DOWNLOADS=never
export PYTHONDONTWRITEBYTECODE=1

git archive --format=tar.gz --prefix=clausewright/ "$source_sha" > "$destination/clausewright-source.tar.gz"
tar -xzf "$destination/clausewright-source.tar.gz" -C "$scratch"
cd "$scratch/clausewright"
uv sync --locked
.venv/bin/python -m unittest discover -s tests -v 2>&1 | tee "$destination/tests.log"
uv build --wheel --out-dir "$destination"
uv export --locked --no-dev --no-emit-project --no-header --format requirements-txt --output-file "$destination/requirements.txt" > /dev/null
uv venv --python "$(cat .python-version)" "$scratch/install"
uv pip sync --python "$scratch/install/bin/python" --require-hashes "$destination/requirements.txt"
uv pip install --python "$scratch/install/bin/python" --no-deps "$destination"/*.whl
cd "$scratch"
installed="$scratch/install/bin/clausewright"
"$installed" acceptance "$scratch/evidence" --source "$source_sha" | tee "$destination/verification.json"
"$installed" verify "$scratch/evidence" --source "$source_sha" > /dev/null
printf '%s\n' "$source_sha" > "$destination/SOURCE_COMMIT"
tar -czf "$destination/clausewright-evidence.tar.gz" -C "$scratch" evidence

if [[ "${CLAUSEWRIGHT_BROWSER_TEST:-0}" == 1 ]]; then
    mkdir "$scratch/browser"
    "$installed" serve --port 0 --vault "$scratch/browser-vault.sqlite" > "$scratch/url" &
    workspace_pid=$!
    trap 'kill "$workspace_pid" 2>/dev/null || true; rm -rf "$scratch"' EXIT
    for i in {1..100}; do
        [[ -s "$scratch/url" ]] && break
        kill -0 "$workspace_pid"
        sleep 0.1
    done
    node "$scratch/clausewright/tools/browser.mjs" "$(head -n1 "$scratch/url")" "$scratch/browser"
    cp "$scratch/browser/browser.json" "$destination/browser.json"
    kill "$workspace_pid"
    trap 'rm -rf "$scratch"' EXIT
fi

cp "$scratch/clausewright/docs/RELEASE.md" "$destination/release-notes.md"
cd "$destination"
python3 - <<'PY'
from hashlib import sha256
from pathlib import Path
assets = sorted(p for p in Path.cwd().glob("*") if p.is_file() and not p.name.startswith("."))
Path("SHA256SUMS").write_text("".join(f"{sha256(p.read_bytes()).hexdigest()}  {p.name}\n" for p in assets))
PY
