#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
app=${1:?Supply the Heroku app name}
ip=${2:?Supply the Oracle VM public IPv4 address}
key=${3:?Supply the path to the SSH private key}
[[ "$ip" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]] || exit 1
remote="ubuntu@$ip"
connect() {
    ssh -i "$key" -o IdentitiesOnly=yes "$remote" "$@"
}
heroku ps --app "$app"
connect 'set -e
    mkdir -p -m 700 volleyball/deploy
    chmod 700 volleyball
    sudo apt-get update
    sudo apt-get install -y python3-venv
    cd volleyball
    python3 -m venv .venv'
COPYFILE_DISABLE=1 tar cf - main.py config.py forecast.py wmo_codes.py deploy/{requirements.txt,launch.py,volleyball.service} |
    connect 'cd volleyball && tar xf -'
connect 'cd volleyball && .venv/bin/pip install --only-binary=:all: -r deploy/requirements.txt && .venv/bin/pip check'
heroku config --json --app "$app" | python3 deploy/launch.py filter |
    connect 'set -e; cd volleyball; umask 077; cat > .env.new; test -s .env.new; mv .env.new .env'
connect 'set -e
    cd volleyball
    .venv/bin/python deploy/launch.py check
    sudo install -m 644 deploy/volleyball.service /etc/systemd/system/
    sudo systemctl daemon-reload'
echo "Prepared. Heroku is unchanged. Follow the cutover steps in deploy/README.md."
