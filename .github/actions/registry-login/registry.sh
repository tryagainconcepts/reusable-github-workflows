#!/usr/bin/env bash
# Steps of the registry-login action. See action.yml.
set -euo pipefail

find_registry() {
  # https://<domain>-<account>.d.codeartifact.<region>.amazonaws.com/pypi/<repository>/simple/
  local pattern='https://([a-z0-9-]+)-([0-9]{12})\.d\.codeartifact\.([a-z0-9-]+)\.amazonaws\.com/'
  local line
  [ -f pyproject.toml ] || return 0
  while IFS= read -r line; do
    if [[ $line =~ ^[[:space:]]*url[[:space:]]*= && $line =~ $pattern ]]; then
      {
        echo "domain=${BASH_REMATCH[1]}"
        echo "owner=${BASH_REMATCH[2]}"
        echo "region=${BASH_REMATCH[3]}"
        echo "role-arn=${ROLE_ARN:-arn:aws:iam::${BASH_REMATCH[2]}:role/github-packages-read}"
      } >> "$GITHUB_OUTPUT"
      echo "Packages come from CodeArtifact."
      return 0
    fi
  done < pyproject.toml
  echo "This project does not use CodeArtifact."
}

get_token() {
  local aws=(aws) token
  # Our own build machines may not have the AWS command.
  command -v aws > /dev/null || aws=(uvx --from awscli aws)
  token="$("${aws[@]}" codeartifact get-authorization-token \
    --domain "$DOMAIN" --domain-owner "$OWNER" --region "$REGION" \
    --duration-seconds 3600 --query authorizationToken --output text)"
  if [ -z "$token" ] || [ "$token" = None ]; then
    echo "::error::CodeArtifact returned no login."
    return 1
  fi
  echo "::add-mask::$token"
  echo "auth=aws:$token" >> "$GITHUB_OUTPUT"
}

case "${1:-}" in
  find) find_registry ;;
  token) get_token ;;
  *) echo "usage: registry.sh find|token" >&2; exit 2 ;;
esac
