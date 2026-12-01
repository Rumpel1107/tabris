#!/usr/bin/env bash
# Deploys a tag from the workbench by running the installed deploy script on the VPS over SSH, with a terminal so sudo's password is answered by whoever runs it. The VPS's script fetches the tag itself, refuses to run off its server and rolls back on any failure.
# Usage: TABRIS_DEPLOY_HOST=<ssh host> tools/remote.sh <tag>
set -euo pipefail

HOST="${TABRIS_DEPLOY_HOST:-}"
DEPLOY_DIR="${TABRIS_DEPLOY_DIR:-/opt/tabris}"

if [ "$#" -ne 1 ]; then
    echo "usage: TABRIS_DEPLOY_HOST=<ssh host> $0 <tag>" >&2
    exit 2
fi

TAG=$1
if [ -z "$HOST" ]; then
    echo "set TABRIS_DEPLOY_HOST to the VPS's SSH host (a name from ~/.ssh/config works)" >&2
    exit 2
fi

# The tag travels inside a command the VPS's shell reads, so only a version's shape passes.
if ! [[ "$TAG" =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
    echo "not a version tag: $TAG (expected something like v0.2.0)" >&2
    exit 2
fi

if ! [[ "$DEPLOY_DIR" =~ ^/[A-Za-z0-9._/-]+$ ]]; then
    echo "not a plain absolute path: $DEPLOY_DIR" >&2
    exit 2
fi

ssh -t "$HOST" "sudo $DEPLOY_DIR/deploy.sh $TAG"
