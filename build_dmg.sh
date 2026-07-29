#!/bin/bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"
APP_NAME="${APP_NAME:-AudioChunker}"
DIST_DIR="${DIST_DIR:-$PROJECT_DIR/dist}"
APP_PATH="${APP_PATH:-$DIST_DIR/$APP_NAME.app}"
APP_EXECUTABLE="${APP_PATH}/Contents/MacOS/${APP_NAME}"
REBUILD_APP="${REBUILD_APP:-0}"
SIGN_IDENTITY="${CODESIGN_IDENTITY:-}"

normalize_arch() {
    case "$1" in
        x86_64|amd64|i386)
            echo "x86_64"
            ;;
        arm64|aarch64)
            echo "arm64"
            ;;
        *)
            echo "$1"
            ;;
    esac
}

detect_bundle_arch() {
    if command -v lipo >/dev/null 2>&1 && [ -f "$APP_EXECUTABLE" ]; then
        local archs
        archs="$(lipo -archs "$APP_EXECUTABLE" 2>/dev/null || true)"
        if [[ "$archs" == *"x86_64"* && "$archs" == *"arm64"* ]]; then
            echo "universal2"
            return
        fi
        for arch in $archs; do
            normalize_arch "$arch"
            return
        done
    fi

    normalize_arch "$(uname -m)"
}

ensure_app_bundle() {
    if [ -d "$APP_PATH" ]; then
        return
    fi

    if [ "$REBUILD_APP" = "1" ]; then
        echo "App bundle not found. Running build_app.sh first..."
        "$PROJECT_DIR/build_app.sh"
        return
    fi

    echo "❌ App bundle not found: $APP_PATH"
    echo "Run ./build_app.sh first, or use REBUILD_APP=1 ./build_dmg.sh"
    exit 1
}

sign_if_requested() {
    local target="$1"
    if [ -z "$SIGN_IDENTITY" ]; then
        return
    fi

    local ENTITLEMENTS_FILE="${ENTITLEMENTS:-$PROJECT_DIR/entitlements.plist}"
    local SIGN_OPTS=(--force --timestamp --options runtime --sign "$SIGN_IDENTITY")
    if [ -f "$ENTITLEMENTS_FILE" ]; then
        SIGN_OPTS+=(--entitlements "$ENTITLEMENTS_FILE")
    fi

    sign_item() {
        codesign "${SIGN_OPTS[@]}" "$1" 2>/dev/null || \
            codesign --force --timestamp --options runtime --sign "$SIGN_IDENTITY" "$1" 2>/dev/null || true
    }

    echo "Signing $(basename "$target") with identity: $SIGN_IDENTITY"
    if [[ "$target" == *.app ]]; then
        rm -rf "$target/Contents/_CodeSignature"
        # 1) Sign all Mach-O files (inside-out)
        while IFS= read -r -d '' binfile; do
            sign_item "$binfile"
        done < <(find "$target" -type f -print0 | while IFS= read -r -d '' f; do
            if file "$f" 2>/dev/null | grep -q 'Mach-O'; then
                printf '%s\0' "$f"
            fi
        done | sort -rz)
        # 2) Sign all .framework bundles (inside-out)
        while IFS= read -r -d '' fw; do
            sign_item "$fw"
        done < <(find "$target" -type d -name "*.framework" -print0 | sort -rz)
        # 3) Sign the .app bundle itself last
        codesign "${SIGN_OPTS[@]}" "$target"
        codesign --verify --deep --strict --verbose=2 "$target"
    else
        codesign --force --timestamp --sign "$SIGN_IDENTITY" "$target"
        codesign --verify --verbose=2 "$target"
    fi
}

ensure_app_bundle

ARCH_LABEL="${ARCH_LABEL:-$(detect_bundle_arch)}"
DMG_NAME="${DMG_NAME:-${APP_NAME}-macOS-${ARCH_LABEL}.dmg}"
DMG_PATH="${DMG_PATH:-$DIST_DIR/$DMG_NAME}"
VOLUME_NAME="${VOLUME_NAME:-${APP_NAME}}"

STAGE_DIR="$(mktemp -d "${TMPDIR:-/tmp}/${APP_NAME}.dmg.XXXXXX")"
cleanup() {
    rm -rf "$STAGE_DIR"
}
trap cleanup EXIT

mkdir -p "$DIST_DIR"
rm -f "$DMG_PATH"

echo "Preparing DMG staging folder..."
ditto "$APP_PATH" "$STAGE_DIR/$APP_NAME.app"
ln -s /Applications "$STAGE_DIR/Applications"

sign_if_requested "$STAGE_DIR/$APP_NAME.app"

echo "Creating DMG: $DMG_PATH"
hdiutil create \
    -volname "$VOLUME_NAME" \
    -srcfolder "$STAGE_DIR" \
    -ov \
    -format UDZO \
    "$DMG_PATH"

sign_if_requested "$DMG_PATH"

echo ""
echo "✅ DMG ready: $DMG_PATH"
echo "Inside the DMG: $APP_NAME.app + Applications shortcut"
if [ -z "$SIGN_IDENTITY" ]; then
    echo "ℹ️ Note: the app is self-contained, but without Developer ID signing/notarization"
    echo "   other Macs may require Right Click > Open or approval in Privacy & Security."
fi
