#!/bin/bash
# ─────────────────────────────────────────────────────────────
#  Audio Chunker — macOS Installer (Apple Silicon)
#  Usage:
#    curl -fsSL https://raw.githubusercontent.com/Pavan-Gopa/AudioChunker/main/install.sh | bash
# ─────────────────────────────────────────────────────────────
set -euo pipefail

REPO="Pavan-Gopa/AudioChunker"
VERSION="v1.0.0"
DMG_NAME="AudioChunker-macOS-arm64.dmg"
APP_NAME="AudioChunker.app"
INSTALL_DIR="/Applications"
DOWNLOAD_URL="https://github.com/${REPO}/releases/download/${VERSION}/${DMG_NAME}"

# ── Colours ──────────────────────────────────────────────────
RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; CYAN='\033[0;36m'; NC='\033[0m'

info()  { printf "${CYAN}▸${NC} %s\n" "$*"; }
ok()    { printf "${GREEN}✔${NC} %s\n" "$*"; }
warn()  { printf "${YELLOW}⚠${NC} %s\n" "$*"; }
fail()  { printf "${RED}✘${NC} %s\n" "$*"; exit 1; }

# ── Pre-flight checks ───────────────────────────────────────
echo ""
printf "${CYAN}╔══════════════════════════════════════════╗${NC}\n"
printf "${CYAN}║     🎵  Audio Chunker Installer  🎵     ║${NC}\n"
printf "${CYAN}╚══════════════════════════════════════════╝${NC}\n"
echo ""

# macOS?
[ "$(uname -s)" = "Darwin" ] || fail "This installer is for macOS only."

# Apple Silicon?
ARCH="$(uname -m)"
if [ "$ARCH" != "arm64" ]; then
    fail "Audio Chunker requires Apple Silicon (arm64). Your Mac is: $ARCH"
fi
ok "Apple Silicon detected ($ARCH)"

# curl available?
command -v curl >/dev/null 2>&1 || fail "curl is required but not found."

# ── Download ─────────────────────────────────────────────────
TMPDIR="$(mktemp -d)"
trap 'rm -rf "$TMPDIR"' EXIT
DMG_PATH="${TMPDIR}/${DMG_NAME}"

info "Downloading Audio Chunker ${VERSION} …"
info "URL: ${DOWNLOAD_URL}"
if ! curl -fSL --progress-bar -o "$DMG_PATH" "$DOWNLOAD_URL"; then
    fail "Download failed. Check your internet connection and try again."
fi
ok "Downloaded $(du -h "$DMG_PATH" | cut -f1)"

# ── Mount ────────────────────────────────────────────────────
info "Mounting disk image …"
MOUNT_OUTPUT="$(hdiutil attach "$DMG_PATH" -nobrowse -noverify 2>&1)"
MOUNT_POINT="$(echo "$MOUNT_OUTPUT" | grep -o '/Volumes/.*' | head -1)"
if [ -z "$MOUNT_POINT" ]; then
    fail "Could not mount the DMG."
fi
ok "Mounted at ${MOUNT_POINT}"

# ── Install ──────────────────────────────────────────────────
SOURCE_APP="${MOUNT_POINT}/${APP_NAME}"
TARGET_APP="${INSTALL_DIR}/${APP_NAME}"

if [ ! -d "$SOURCE_APP" ]; then
    hdiutil detach "$MOUNT_POINT" -quiet 2>/dev/null || true
    fail "${APP_NAME} not found inside the disk image."
fi

# Remove previous version if present
if [ -d "$TARGET_APP" ]; then
    warn "Removing existing ${APP_NAME} from ${INSTALL_DIR} …"
    rm -rf "$TARGET_APP"
fi

info "Copying ${APP_NAME} → ${INSTALL_DIR} …"
cp -R "$SOURCE_APP" "$TARGET_APP"
ok "Installed to ${TARGET_APP}"

# ── Unmount & clean up ──────────────────────────────────────
info "Cleaning up …"
hdiutil detach "$MOUNT_POINT" -quiet 2>/dev/null || true

# Remove quarantine flag so Gatekeeper doesn't prompt on first launch
xattr -dr com.apple.quarantine "$TARGET_APP" 2>/dev/null || true
ok "Quarantine flag cleared"

# ── Done ─────────────────────────────────────────────────────
echo ""
printf "${GREEN}╔══════════════════════════════════════════╗${NC}\n"
printf "${GREEN}║   ✅  Audio Chunker installed!          ║${NC}\n"
printf "${GREEN}╚══════════════════════════════════════════╝${NC}\n"
echo ""
info "Launch it from Spotlight (⌘ Space → \"Audio Chunker\")"
info "Or run:  open -a \"Audio Chunker\""
echo ""
