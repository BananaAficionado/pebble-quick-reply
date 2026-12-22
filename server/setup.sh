#!/bin/sh
# Makes .env with a new key if there isn't one, then prints the code that pairs your phone.
#   ./setup.sh                 first time, or to see the code again
#   ./setup.sh 100.x.y.z       the server's address has changed
#   ./setup.sh --new-key       locks out every phone paired so far
set -eu
cd "$(dirname "$0")"
umask 077

put() {  # put NAME VALUE: sets it in .env, replacing any value there.
  { grep -v "^$1=" .env || true; echo "$1=$2"; } > .env.new
  mv .env.new .env
}
get() { sed -n "s/^$1=//p" .env | tail -1; }
new_key() { od -An -N32 -tx1 /dev/urandom | tr -d ' \n'; }

address=
fresh=
for a in "$@"; do
  case $a in
    --new-key) fresh=1 ;;
    -*) echo "Unknown option $a" >&2; exit 1 ;;
    *) address=$a ;;
  esac
done

[ -f .env ] || cp .env.example .env
chmod 600 .env
if [ -z "$(get QR_KEY)" ] || [ -n "$fresh" ]; then put QR_KEY "$(new_key)"; fi
if [ -z "$(get QR_TIMEZONE)" ]; then
  zone=$(readlink /etc/localtime 2>/dev/null | sed -n 's|.*/zoneinfo/||p')
  put QR_TIMEZONE "${zone:-UTC}"
fi
[ -n "$address" ] || address=$(get QR_ADDRESS)
[ -n "$address" ] || address=$(tailscale ip -4 2>/dev/null | head -1) || true
if [ -z "$address" ]; then
  echo "What is this server's Tailscale address? Run: ./setup.sh 100.x.y.z" >&2
  exit 1
fi
put QR_ADDRESS "$address"

cat <<END
Pairing code for the Quick Reply settings in the Pebble app:

  $address:8787#$(get QR_KEY)

It lets whoever has it read and answer your messages, so treat it like a password.
Start the server with "docker compose up -d", or "./run.sh" without Docker.
END
