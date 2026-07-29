#!/bin/bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"
DIST_DIR="${DIST_DIR:-$PROJECT_DIR/dist}"
APP_NAME="${APP_NAME:-AudioChunker}"
NOTARY_PROFILE="${NOTARY_PROFILE:-}"
DMG_PATH="${DMG_PATH:-}"
APPLE_ID="${APPLE_ID:-}"
APPLE_PASSWORD="${APPLE_PASSWORD:-}"
TEAM_ID="${TEAM_ID:-}"
KEY_PATH="${APPSTORE_KEY_PATH:-}"
KEY_ID="${APPSTORE_KEY_ID:-}"
ISSUER_ID="${APPSTORE_ISSUER_ID:-}"

resolve_default_dmg() {
    local matches=()
    while IFS= read -r path; do
        matches+=("$path")
    done < <(find "$DIST_DIR" -maxdepth 1 -type f -name "${APP_NAME}-macOS-*.dmg" | sort)

    if [ "${#matches[@]}" -eq 0 ]; then
        return 1
    fi

    printf '%s\n' "${matches[-1]}"
}

build_auth_args() {
    if [ -n "$NOTARY_PROFILE" ]; then
        printf '%s\n' "-p" "$NOTARY_PROFILE"
        return
    fi

    if [ -n "$KEY_PATH" ] && [ -n "$KEY_ID" ]; then
        printf '%s\n' "-k" "$KEY_PATH" "-d" "$KEY_ID"
        if [ -n "$ISSUER_ID" ]; then
            printf '%s\n' "-i" "$ISSUER_ID"
        fi
        return
    fi

    if [ -n "$APPLE_ID" ] && [ -n "$TEAM_ID" ]; then
        printf '%s\n' "--apple-id" "$APPLE_ID" "--team-id" "$TEAM_ID"
        if [ -n "$APPLE_PASSWORD" ]; then
            printf '%s\n' "--password" "$APPLE_PASSWORD"
        fi
        return
    fi

    return 1
}

if [ -z "$DMG_PATH" ]; then
    if ! DMG_PATH="$(resolve_default_dmg)"; then
        echo "❌ No DMG found in $DIST_DIR"
        echo "Run ./build_release.sh first, or set DMG_PATH=/path/to/file.dmg"
        exit 1
    fi
fi

if [ ! -f "$DMG_PATH" ]; then
    echo "❌ DMG not found: $DMG_PATH"
    exit 1
fi

AUTH_ARGS=()
while IFS= read -r line; do
    AUTH_ARGS+=("$line")
done < <(build_auth_args)
if [ "${#AUTH_ARGS[@]}" -eq 0 ]; then
    echo "❌ Missing notarization credentials."
    echo "Use one of these approaches:"
    echo "  1. NOTARY_PROFILE=AudioChunkerNotary"
    echo "  2. APPLE_ID=... TEAM_ID=... APPLE_PASSWORD=..."
    echo "  3. APPSTORE_KEY_PATH=... APPSTORE_KEY_ID=... APPSTORE_ISSUER_ID=..."
    exit 1
fi

echo "Submitting DMG for notarization: $DMG_PATH"
xcrun notarytool submit "$DMG_PATH" "${AUTH_ARGS[@]}" --wait --timeout 30m

echo "Stapling notarization ticket..."
xcrun stapler staple "$DMG_PATH"
xcrun stapler validate "$DMG_PATH"

echo ""
echo "✅ Notarization complete: $DMG_PATH"
