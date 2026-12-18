#!/usr/bin/env bash
# Assembles build/site, the directory wrangler.jsonc serves: site/ with the
# client list put in place of the home page's <!-- clients --> marker. The list
# names Yudame's clients, so it lives in the private Valor folder, never in this
# public repository. scripts/deploy-site.sh runs this first.
set -euo pipefail
cd "$(dirname "$0")/.."
CLIENTS="${VALOR_SITE_CLIENTS:-$HOME/Desktop/Valor/projects/valorengels-site/clients.html}"
OUT="${VALOR_SITE_OUT:-build/site}"
[ -f "$CLIENTS" ] || { echo "build-site: no client list at $CLIENTS; nothing built" >&2; exit 1; }
rm -rf "$OUT"
mkdir -p "$(dirname "$OUT")"
cp -R site "$OUT"
python3 - "$OUT/index.html" "$CLIENTS" <<'PY'
import sys
index, clients = sys.argv[1], open(sys.argv[2]).read()
page = open(index).read()
assert page.count("<!-- clients -->") == 1, "index.html needs one <!-- clients --> marker"
open(index, "w").write(page.replace("<!-- clients -->", clients.rstrip("\n")))
PY
echo "build-site: $OUT"
