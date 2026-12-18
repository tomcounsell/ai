#!/usr/bin/env bash
# Copies valorengels.com as it was live on 2026-12-18 before the profile and
# portfolio rebuild (site/ at 0c8960476, the commit before 5d2717574) into
# site/old/, so it can be compared from the browser at /old/. Root-absolute
# href, src and data references are rewritten to /old/ so its links stay inside
# the archive; /activity.svg, the live commits graphic, is left as it is.
# robots.txt and sitemap.xml are not copied. Run once; the output is committed.
set -euo pipefail
cd "$(dirname "$0")/.."
REF="${1:-0c8960476}"
rm -rf site/old
git ls-tree -r --name-only "$REF" -- site | while read -r path; do
  rel="${path#site/}"
  case "$rel" in robots.txt|sitemap.xml) continue ;; esac
  mkdir -p "site/old/$(dirname "$rel")"
  case "$rel" in
    *.html|*.css|*.js)
      git show "$REF:$path" | perl -pe 's{\b(href|src|data)="/(?!activity\.svg")}{$1="/old/}g' > "site/old/$rel" ;;
    *) git show "$REF:$path" > "site/old/$rel" ;;
  esac
done
