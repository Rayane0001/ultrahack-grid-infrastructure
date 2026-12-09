#!/bin/sh
# Deploy to the VM (O1): code by rsync (the repo is private, the VM holds no git credentials), then restart.
#   scripts/deploy.sh               code only
#   scripts/deploy.sh --data        also the database, extraction cache and spike model from this laptop (first time)
# Needs: ssh access as onrecord@$HOST; the VM's .env is written once by hand (secrets never leave in git).
set -eu
HOST=${ONRECORD_HOST:-onrecord-c1.polandcentral.cloudapp.azure.com}
cd "$(dirname "$0")/.."
git ls-files -z | rsync -az --from0 --files-from=- . "onrecord@$HOST:app/"
if [ "${1:-}" = "--data" ]; then
  sqlite3 data/onrecord.db ".backup /tmp/onrecord-deploy.db"
  ssh "onrecord@$HOST" "mkdir -p app/data"
  rsync -az --info=progress2 /tmp/onrecord-deploy.db "onrecord@$HOST:app/data/onrecord.db"
  rsync -az data/extract data/spike_model.pkl "onrecord@$HOST:app/data/"
  rm /tmp/onrecord-deploy.db
fi
ssh "onrecord@$HOST" 'set -e
  command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh
  cd app
  teams=$(grep -qE "^CLIENT_ID=." .env && echo yes || true)
  ~/.local/bin/uv sync --frozen ${teams:+--extra teams}
  if ! command -v caddy >/dev/null || ! command -v pdftotext >/dev/null; then
    sudo apt-get update -q && sudo apt-get install -yq caddy poppler-utils sqlite3; fi
  host=$(grep -E "^PUBLIC_URL=" .env | cut -d/ -f3)
  printf "%s {\n  handle /api/messages* {\n    reverse_proxy 127.0.0.1:3978\n  }\n  handle {\n    reverse_proxy 127.0.0.1:8000 {\n      flush_interval -1\n    }\n  }\n}\n" "$host" | sudo tee /etc/caddy/Caddyfile >/dev/null
  services="onrecord-web onrecord-worker${teams:+ onrecord-teams}"
  for s in $services; do sudo cp deploy/$s.service /etc/systemd/system/; done
  sudo systemctl daemon-reload
  sudo systemctl enable -q --now $services caddy
  sudo systemctl restart $services caddy
  systemctl is-active $services caddy
  ~/.local/bin/uv run onrecord journal note "deploy from a laptop: code'"${1:+ and database}"'"'
