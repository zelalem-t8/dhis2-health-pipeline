#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

HOST=${HOST:?Set HOST to the server public IP, e.g. HOST=129.151.10.20 ./deploy.sh}
SSH_USER=${SSH_USER:-ubuntu}
SSH_KEY=${SSH_KEY:-$HOME/.ssh/dhis2_oracle}
SITE=${SITE_ADDRESS:-${HOST//./-}.sslip.io}
ssh_opts=(-i "$SSH_KEY" -o StrictHostKeyChecking=accept-new -o ServerAliveInterval=30)

if [[ -n "$(git status --porcelain)" ]]; then
  echo "Commit your changes first: the server receives the last commit (git archive HEAD), never local files." >&2
  exit 1
fi

mkdir -p build
git -C ../.. archive --format=tar.gz -o "$PWD/build/app.tar.gz" HEAD
echo "Packaged $(git rev-parse --short HEAD); deploying to $SSH_USER@$HOST as $SITE"

# The assistant's LLM settings go straight from the local .env to a root-only file on the server.
llm_settings=$(grep -E '^(LLM_PROVIDER|LLM_MODEL|GEMINI_API_KEY|GROQ_API_KEY)=.' ../../.env 2>/dev/null || true)
if [[ -n "$llm_settings" ]]; then
  echo "Sending the assistant's LLM settings ($(echo "$llm_settings" | cut -d= -f1 | paste -sd, -))"
  ssh "${ssh_opts[@]}" "$SSH_USER@$HOST" \
    'sudo install -d -m 700 /etc/dhis2-health && sudo install -m 600 /dev/stdin /etc/dhis2-health/llm.env' <<<"$llm_settings"
fi

scp "${ssh_opts[@]}" build/app.tar.gz "$SSH_USER@$HOST:/tmp/dhis2-app.tar.gz"
ssh "${ssh_opts[@]}" "$SSH_USER@$HOST" "sudo bash -s -- /tmp/dhis2-app.tar.gz $SITE" < ../server/release.sh

echo "Dashboard: https://$SITE/superset/dashboard/dhis2-health/"
echo "Assistant: https://$SITE/ask/"
