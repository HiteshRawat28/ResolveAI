#!/usr/bin/env sh
set -eu

api_port="${API_PORT:-8000}"
simulator_port="${SIMULATOR_PORT:-8001}"
web_port="${WEB_PORT:-5173}"

wait_for_url() {
  label="$1"
  url="$2"
  print_body="$3"
  attempt=1

  while [ "$attempt" -le 30 ]; do
    if response=$(curl --fail --silent --show-error "$url" 2>/dev/null); then
      if [ "$print_body" = "yes" ]; then
        printf '%s\n' "$response"
      else
        printf '%s: ok\n' "$label"
      fi
      return 0
    fi
    attempt=$((attempt + 1))
    sleep 1
  done

  printf '%s did not become healthy: %s\n' "$label" "$url" >&2
  return 1
}

wait_for_url "api" "http://localhost:${api_port}/health/ready" "yes"
wait_for_url "simulator" "http://localhost:${simulator_port}/health/ready" "yes"
wait_for_url "web" "http://localhost:${web_port}" "no"
