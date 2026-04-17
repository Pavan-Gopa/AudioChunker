#!/bin/bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"
SKIP_APP_BUILD=0
NOTARIZE_RELEASE=0

for arg in "$@"; do
    case "$arg" in
        --skip-app)
            SKIP_APP_BUILD=1
            ;;
        --notarize)
            NOTARIZE_RELEASE=1
            ;;
        *)
            echo "Unknown argument: $arg"
            echo "Usage: ./build_release.sh [--skip-app] [--notarize]"
            exit 1
            ;;
    esac
done

if [ "$SKIP_APP_BUILD" -ne 1 ]; then
    "$PROJECT_DIR/build_app.sh"
fi

"$PROJECT_DIR/build_dmg.sh"

if [ "$NOTARIZE_RELEASE" -eq 1 ]; then
    "$PROJECT_DIR/notarize_dmg.sh"
fi
