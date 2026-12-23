#!/bin/sh
# Build the web UI for /dcdc/ into public/ (served by Workers Static Assets, deployed with the Worker).
# Run by `wrangler deploy` (see "build" in wrangler.jsonc); needs Node and pnpm.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
cd "$here/../../web"
pnpm install --frozen-lockfile
DCDC_BASE=/dcdc/ pnpm exec vp build --outDir "$here/.ui-dist" --emptyOutDir
rm -rf "$here/public"
mkdir -p "$here/public/tool"
mv "$here/.ui-dist" "$here/public/dcdc"
# hashed build files never change under the same name; everything else revalidates (ETag)
cat > "$here/public/_headers" <<'H'
/dcdc/assets/*
  Cache-Control: public, max-age=31536000, immutable
H
