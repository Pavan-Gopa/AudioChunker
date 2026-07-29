#!/bin/bash
set -euo pipefail

cd "$(dirname "$0")"

IDENTITY="${CODESIGN_IDENTITY:-Developer ID Application: Stichting Kadamba Foundation (438UQRF7JV)}"
ENTITLEMENTS="${ENTITLEMENTS:-$(pwd)/entitlements.plist}"
APP="${1:-dist/AudioChunker.app}"

if [ ! -d "$APP" ]; then
    echo "❌ App bundle not found: $APP"
    exit 1
fi

echo "🔏 Re-signing $APP with: $IDENTITY"
echo "📋 Entitlements: $ENTITLEMENTS"

SIGN_OPTS=(--force --timestamp --options runtime --sign "$IDENTITY")
if [ -f "$ENTITLEMENTS" ]; then
    SIGN_OPTS+=(--entitlements "$ENTITLEMENTS")
fi

sign_item() {
    codesign "${SIGN_OPTS[@]}" "$1" 2>/dev/null || \
        codesign --force --timestamp --options runtime --sign "$IDENTITY" "$1" 2>/dev/null || true
}

# Remove old signature
rm -rf "$APP/Contents/_CodeSignature"

# 1) Sign all Mach-O files (inside-out via reverse sort)
echo "  🔍 Signing Mach-O files..."
COUNT=0
while IFS= read -r -d '' binfile; do
    sign_item "$binfile"
    COUNT=$((COUNT + 1))
done < <(find "$APP" -type f -print0 | while IFS= read -r -d '' f; do
    if file "$f" 2>/dev/null | grep -q 'Mach-O'; then
        printf '%s\0' "$f"
    fi
done | sort -rz)
echo "  ✅ Signed $COUNT Mach-O files."

# 2) Sign all .framework bundles (inside-out)
echo "  🔍 Signing .framework bundles..."
FWCOUNT=0
while IFS= read -r -d '' fw; do
    sign_item "$fw"
    FWCOUNT=$((FWCOUNT + 1))
done < <(find "$APP" -type d -name "*.framework" -print0 | sort -rz)
echo "  ✅ Signed $FWCOUNT framework bundles."

# 3) Sign the .app bundle itself (last)
echo "  🔏 Signing .app bundle..."
codesign "${SIGN_OPTS[@]}" "$APP"

# 4) Verify
echo "  🔍 Verifying..."
if codesign --verify --deep --strict --verbose=2 "$APP" 2>&1; then
    echo "  ✅ Signature verification PASSED."
else
    echo "  ⚠️  Signature verification had issues."
    exit 1
fi

echo ""
echo "✅ Re-signing complete."
