set -ex
export DEBIAN_FRONTEND=noninteractive
curl -fsSL https://deb.nodesource.com/setup_22.x | sudo -E bash - >/dev/null
sudo apt-get install -y -q nodejs postgresql >/dev/null
HBA=$(sudo -u postgres psql -Atc 'show hba_file')
sudo sed -i -E 's/^(host\s+all\s+all\s+(127\.0\.0\.1\/32|::1\/128)\s+)\S+/\1trust/' "$HBA"
sudo systemctl enable postgresql && sudo systemctl restart postgresql
sudo -u postgres createuser -s runner
psql -h localhost -d postgres -c 'select 1' >/dev/null
npm ci --no-audit --no-fund 2>&1 | tail -3
npx playwright install --with-deps chromium 2>&1 | tail -2
node --version; du -sh node_modules
