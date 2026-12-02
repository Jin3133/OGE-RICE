#!/bin/sh
set -eu
cd "$(dirname "$0")"
docker info --format '{{.OSType}}'
if command -v sha256sum >/dev/null 2>&1; then
  sha256sum -c images/SHA256SUMS.txt
else
  shasum -a 256 -c images/SHA256SUMS.txt
fi
ensure_image() {
  ref="$1"; expected="$2"; archive="$3"
  actual=$(docker image inspect "$ref" --format '{{.Id}}' 2>/dev/null || true)
  if [ "$actual" != "$expected" ]; then
    docker load -i "$archive"
    [ "$(docker image inspect "$ref" --format '{{.Id}}')" = "$expected" ]
  fi
}
ensure_image '@APP_IMAGE@' '@APP_ID@' 'images/app.tar'
ensure_image '@DB_IMAGE@' '@DB_ID@' 'images/postgis.tar'
if [ ! -f .env.review ]; then
  (umask 077; printf 'OGE_REVIEW_DB_PASSWORD=%s\nOGE_REVIEW_PORT=8080\n' "$(openssl rand -hex 24)" > .env.review)
fi
export OGE_REVIEW_IMAGE='@APP_IMAGE@'
docker compose --env-file .env.review -p oge-rice-review-current -f compose.review.yml -f compose.bundle.yml up -d --no-build --pull never --wait --wait-timeout 180
port=${OGE_REVIEW_PORT:-$(sed -n 's/^OGE_REVIEW_PORT=//p' .env.review | tr -d '\r')}
url="http://127.0.0.1:${port:-8080}"
printf 'Ready: %s\n' "$url"
if command -v open >/dev/null 2>&1; then open "$url"; fi
