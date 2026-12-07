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
  cd app && ~/.local/bin/uv sync --frozen
  if ! command -v caddy >/dev/null || ! command -v pdftotext >/dev/null; then
    sudo apt-get update -q && sudo apt-get install -yq caddy poppler-utils sqlite3; fi
  host=$(grep -E "^PUBLIC_URL=" .env | cut -d/ -f3)
  printf "%s {\n  reverse_proxy 127.0.0.1:8000 {\n    flush_interval -1\n  }\n}\n" "$host" | sudo tee /etc/caddy/Caddyfile >/dev/null
  sudo cp deploy/onrecord-web.service deploy/onrecord-worker.service /etc/systemd/system/
  sudo systemctl daemon-reload
  sudo systemctl enable -q --now onrecord-web onrecord-worker caddy
  sudo systemctl restart onrecord-web onrecord-worker caddy
  systemctl is-active onrecord-web onrecord-worker caddy'
