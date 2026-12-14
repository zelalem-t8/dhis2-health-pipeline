#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

if [[ -n "$(git status --porcelain)" ]]; then
  echo "Commit your changes first: the server receives the last commit (git archive HEAD), never local files." >&2
  exit 1
fi

mkdir -p build
git -C ../.. archive --format=tar.gz -o "$PWD/build/app.tar.gz" HEAD
echo "Packaged $(git rev-parse --short HEAD) into build/app.tar.gz"

terraform -chdir=terraform init -input=false
terraform -chdir=terraform apply "$@"

if [[ "${UPDATE:-}" == "1" ]]; then
  region=$(terraform -chdir=terraform output -raw instance_id >/dev/null && terraform -chdir=terraform console <<<'var.region' | tr -d '"')
  instance=$(terraform -chdir=terraform output -raw instance_id)
  echo "Redeploying release on $instance"
  aws ssm send-command --region "$region" --instance-ids "$instance" \
    --document-name AWS-RunShellScript --comment "dhis2 redeploy" \
    --parameters 'commands=["/usr/local/sbin/dhis2-deploy"]' \
    --query Command.CommandId --output text
fi

terraform -chdir=terraform output dashboard_url
