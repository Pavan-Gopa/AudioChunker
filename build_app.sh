#!/bin/bash
# Скрипт для сборки Python-приложения в Mac `.app` бандл

# Проверка архитектуры — allow overriding with environment variable ARCH
ARCH=${ARCH:-$(uname -m)}
# Normalize common values to canonical short names used for bundles
case "$ARCH" in
  x86_64|amd64|i386)
    ARCH_SHORT="x86_64"
    ;;
  arm64|aarch64)
    ARCH_SHORT="arm64"
    ;;
  *)
    ARCH_SHORT="$ARCH"
    ;;
esac
echo "Detected target architecture: $ARCH_SHORT"

PYTHON_BIN="${PYTHON_BIN:-python3}"
if [ -x ".venv/bin/python" ]; then
    PYTHON_BIN="$(pwd)/.venv/bin/python"
fi
echo "Using Python interpreter: $PYTHON_BIN"

echo "1. Установка зависимостей..."
"$PYTHON_BIN" -m pip install -r requirements.txt -q

echo "2. Сборка приложения в .app..."
APP_ICON="${APP_ICON:-Spline.icns}"
ICON_FLAG=""
if [ -f "$APP_ICON" ]; then
    ICON_FLAG="--icon=$APP_ICON"
    echo "  🎨 Иконка найдена: $APP_ICON"
else
    echo "  ⚠️ Иконка не найдена: $APP_ICON (сборка без иконки)"
fi

# Создаем временный файл версии
VERSION_FILE=$(mktemp)
cat > "$VERSION_FILE" << EOF
VSVersionInfo(
  ffi=FixedFileInfo(
    filevers=(1, 0, 0, 0),
    prodvers=(1, 0, 0, 0),
    mask=0x3f,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0)
  ),
  kids=[
    StringFileInfo([
      StringTable(
        u'040904B0',
        [StringStruct(u'CompanyName', u'Audio Chunker'),
         StringStruct(u'FileDescription', u'Audio slicing and joining tool'),
         StringStruct(u'FileVersion', u'1.0.0'),
         StringStruct(u'InternalName', u'AudioChunker'),
         StringStruct(u'LegalCopyright', u'Copyright (C) 2024'),
         StringStruct(u'OriginalFilename', u'AudioChunker.app'),
         StringStruct(u'ProductName', u'Audio Chunker'),
         StringStruct(u'ProductVersion', u'1.0.0')])
    ]),
    VarFileInfo([VarStruct(u'Translation', [1033, 1200])])
  ]
)
EOF

# PyInstaller handles architecture based on the current Python interpreter.
# To support Intel (x86_64) on Apple Silicon (arm64), we can use the --target-arch flag if PyInstaller version supports it,
# or we ensure the build is done with the target architecture's Python.
# For universal2 builds, we'd typically use a different approach, but for standard x86_64 targeting:

TARGET_ARCH=""
if [ "$ARCH" == "arm64" ]; then
    echo "  💡 Hint: To build for Intel Mac from Apple Silicon, run: ARCH=x86_64 ./build_app.sh"
    # Note: PyInstaller doesn't have a simple --target-arch flag for cross-compiling different Python architectures.
    # It bundles the current Python interpreter.
fi

# Dynamically determine the PyQt6 plugin paths to avoid version mismatches
PYQT6_PLUGIN_BASE=$("$PYTHON_BIN" -c "import PyQt6; import os; print(os.path.join(os.path.dirname(PyQt6.__file__), 'Qt6/plugins'))")
MULTIMEDIA_PLUGIN_PATH="$PYQT6_PLUGIN_BASE/multimedia"
PLATFORMS_PLUGIN_PATH="$PYQT6_PLUGIN_BASE/platforms"
STYLES_PLUGIN_PATH="$PYQT6_PLUGIN_BASE/styles"
ICONENGINES_PLUGIN_PATH="$PYQT6_PLUGIN_BASE/iconengines"

# Identify FFmpeg shared libraries (dylib) in /opt/local/lib
# PyInstaller needs the actual shared libraries for the Qt plugin to function
FFMPEG_LIBS=$(find /opt/local/lib -name "libavutil*.dylib" -o -name "libavcodec*.dylib" -o -name "libavformat*.dylib" -o -name "libswresample*.dylib" -o -name "libswscale*.dylib" | tr '\n' ' ')

# Convert list of libs into PyInstaller --add-binary flags
# We use an array for binary flags to avoid shell quoting issues with PyInstaller
BINARY_FLAGS=()
for lib in $FFMPEG_LIBS; do
    BINARY_FLAGS+=("--add-binary=$lib:.")
done

# Ensure prebuilt ffmpeg is available for bundling (prefer existing files).
# We only bundle the ffmpeg binary matching the requested target arch (ARCH_SHORT).
FFMPEG_BUNDLE_DIR="dist/ffmpeg-bundle"
FFMPEG_TARGET="$FFMPEG_BUNDLE_DIR/ffmpeg-$ARCH_SHORT"
FFMPEG_BUNDLE_PATH="$FFMPEG_BUNDLE_DIR/ffmpeg" # canonical name used when packaging
FFPROBE_BUNDLE_PATH="$FFMPEG_BUNDLE_DIR/ffprobe"

# Prefer any already-present binary in the bundle directory (canonical, arch-specific, or extracted).
mkdir -p "$FFMPEG_BUNDLE_DIR"
FFMPEG_TARGET_BIN=""

# 1) Canonical path
if [ -x "$FFMPEG_BUNDLE_PATH" ]; then
  echo "  🔍 Using existing canonical ffmpeg at $FFMPEG_BUNDLE_PATH"
  FFMPEG_TARGET_BIN="$FFMPEG_BUNDLE_PATH"
fi

# 2) Arch-specific file or inner 'ffmpeg' inside arch directory
if [ -z "$FFMPEG_TARGET_BIN" ]; then
  if [ -x "$FFMPEG_TARGET" ]; then
    FFMPEG_TARGET_BIN="$FFMPEG_TARGET"
  elif [ -d "$FFMPEG_TARGET" ] && [ -x "$FFMPEG_TARGET/ffmpeg" ]; then
    FFMPEG_TARGET_BIN="$FFMPEG_TARGET/ffmpeg"
  elif [ -f "$FFMPEG_TARGET" ]; then
    FFMPEG_TARGET_BIN="$FFMPEG_TARGET"
  fi
fi

# 3) Scan bundle folder for any candidate ffmpeg files and pick one that matches arch
if [ -z "$FFMPEG_TARGET_BIN" ]; then
  while IFS= read -r cand; do
    # make executable if not already
    if [ ! -x "$cand" ]; then
      chmod +x "$cand" 2>/dev/null || true
    fi
    if [ -x "$cand" ]; then
      if command -v lipo >/dev/null 2>&1; then
        CARCHS=$(lipo -archs "$cand" 2>/dev/null || true)
        if echo "$CARCHS" | grep -q "$ARCH_SHORT"; then
          FFMPEG_TARGET_BIN="$cand"
          break
        fi
      else
        FILEOUT=$(file "$cand" 2>/dev/null || true)
        if echo "$FILEOUT" | grep -qi "$ARCH_SHORT"; then
          FFMPEG_TARGET_BIN="$cand"
          break
        fi
      fi
    fi
  done < <(find "$FFMPEG_BUNDLE_DIR" -maxdepth 3 -type f -iname 'ffmpeg*' 2>/dev/null)
fi

# 4) If still not found, attempt to download from Tyrrrz/FFmpegBin GitHub releases (prefer arch match)
if [ -z "$FFMPEG_TARGET_BIN" ]; then
  echo "  ⬇️ No existing ffmpeg for $ARCH_SHORT found locally; attempting GitHub releases (Tyrrrz/FFmpegBin)..."
  TMPZIP=$(mktemp -t ffmpegzip)
  FFMPEG_GITHUB_URL=$("$PYTHON_BIN" - "$ARCH_SHORT" <<'PY'
import sys, json, urllib.request
arch = sys.argv[1].lower()
url = 'https://api.github.com/repos/Tyrrrz/FFmpegBin/releases/latest'
req = urllib.request.Request(url, headers={'User-Agent':'FFmpeg-Bundler'})
try:
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.load(resp)
except Exception:
    sys.exit(0)
assets = data.get('assets', []) if isinstance(data, dict) else []
candidates = []
for a in assets:
    name = (a.get('name') or '').lower()
    download = a.get('browser_download_url')
    if not name or not download:
        continue
    if 'mac' in name or 'darwin' in name or 'osx' in name or 'macos' in name:
        if arch in name:
            print(download); sys.exit(0)
        if 'universal' in name or 'universal2' in name or 'fat' in name:
            candidates.append(download)
        if arch == 'arm64' and ('aarch64' in name or 'arm64' in name or 'm1' in name or 'm2' in name):
            print(download); sys.exit(0)
        if arch in ('x86_64','x86') and ('x86_64' in name or 'intel' in name or 'amd64' in name or 'x64' in name):
            print(download); sys.exit(0)
if candidates:
    print(candidates[0]); sys.exit(0)
for a in assets:
    name = (a.get('name') or '').lower()
    if 'mac' in name or 'darwin' in name or 'macos' in name:
        print(a.get('browser_download_url')); sys.exit(0)
sys.exit(0)
PY
)

  if [ -n "$FFMPEG_GITHUB_URL" ]; then
    if curl -sSL "$FFMPEG_GITHUB_URL" -o "$TMPZIP"; then
      unzip -oq "$TMPZIP" -d "$FFMPEG_BUNDLE_DIR" || true
      EXTRACTED=$(find "$FFMPEG_BUNDLE_DIR" -maxdepth 3 -type f -iname 'ffmpeg*' | head -n1)
      if [ -n "$EXTRACTED" ]; then
        mv -f "$EXTRACTED" "$FFMPEG_TARGET" 2>/dev/null || cp -f "$EXTRACTED" "$FFMPEG_TARGET" 2>/dev/null || true
        chmod +x "$FFMPEG_TARGET" 2>/dev/null || true
        echo "  ✅ ffmpeg downloaded to $FFMPEG_TARGET"
        if [ -d "$FFMPEG_TARGET" ] && [ -x "$FFMPEG_TARGET/ffmpeg" ]; then
          FFMPEG_TARGET_BIN="$FFMPEG_TARGET/ffmpeg"
        else
          FFMPEG_TARGET_BIN="$FFMPEG_TARGET"
        fi
      else
        echo "  ⚠️ ffmpeg binary not found inside downloaded GitHub archive"
      fi
      rm -f "$TMPZIP"
    else
      echo "  ⚠️ Failed to download ffmpeg from GitHub releases. Falling back to evermeet..."
      FFMPEG_URL="https://evermeet.cx/ffmpeg/ffmpeg-8.1.zip"
      if curl -sSL "$FFMPEG_URL" -o "$TMPZIP"; then
        unzip -oq "$TMPZIP" -d "$FFMPEG_BUNDLE_DIR" || true
        EXTRACTED=$(find "$FFMPEG_BUNDLE_DIR" -maxdepth 3 -type f -iname 'ffmpeg*' | head -n1)
        if [ -n "$EXTRACTED" ]; then
          mv -f "$EXTRACTED" "$FFMPEG_TARGET" 2>/dev/null || cp -f "$EXTRACTED" "$FFMPEG_TARGET" 2>/dev/null || true
          chmod +x "$FFMPEG_TARGET" 2>/dev/null || true
          echo "  ✅ ffmpeg downloaded to $FFMPEG_TARGET (evermeet fallback)"
          if [ -d "$FFMPEG_TARGET" ] && [ -x "$FFMPEG_TARGET/ffmpeg" ]; then
            FFMPEG_TARGET_BIN="$FFMPEG_TARGET/ffmpeg"
          else
            FFMPEG_TARGET_BIN="$FFMPEG_TARGET"
          fi
        else
          echo "  ⚠️ ffmpeg binary not found inside evermeet archive"
        fi
        rm -f "$TMPZIP"
      else
        echo "  ⚠️ Failed to download ffmpeg automatically. Please provide a $ARCH_SHORT ffmpeg binary at $FFMPEG_TARGET"
      fi
    fi
  else
    echo "  ⚠️ No suitable asset found on GitHub releases for $ARCH_SHORT. Try placing a local binary at $FFMPEG_TARGET"
  fi
fi

# Verify architecture of the chosen ffmpeg (if present)
if [ -n "$FFMPEG_TARGET_BIN" ] && [ -f "$FFMPEG_TARGET_BIN" ]; then
  if command -v lipo >/dev/null 2>&1; then
    ARCHS=$(lipo -archs "$FFMPEG_TARGET_BIN" 2>/dev/null || true)
    if echo "$ARCHS" | grep -q "$ARCH_SHORT"; then
      echo "  🔍 Verified ffmpeg contains arch: $ARCHS"
    else
      echo "  ⚠️ Chosen ffmpeg arch ($ARCHS) does not match requested $ARCH_SHORT."
      echo "  Please provide a $ARCH_SHORT ffmpeg binary at $FFMPEG_TARGET_BIN"
      FFMPEG_TARGET_BIN=""
    fi
  else
    FILEOUT=$(file "$FFMPEG_TARGET_BIN" 2>/dev/null || true)
    if echo "$FILEOUT" | grep -qi "$ARCH_SHORT"; then
      echo "  🔍 Verified ffmpeg via 'file': $FILEOUT"
    else
      echo "  ⚠️ Could not verify ffmpeg architecture. Please ensure $FFMPEG_TARGET_BIN is $ARCH_SHORT."
      FFMPEG_TARGET_BIN=""
    fi
  fi
fi

# Prepare ffmpeg add-binary flag (prefer the requested-arch bundle)
FFMPEG_ADD_BINARY=""
if [ -x "$FFMPEG_TARGET_BIN" ]; then
  cp -f "$FFMPEG_TARGET_BIN" "$FFMPEG_BUNDLE_PATH" >/dev/null 2>&1 || true
  chmod +x "$FFMPEG_BUNDLE_PATH" || true
  FFMPEG_ADD_BINARY="--add-binary=$FFMPEG_BUNDLE_PATH:."
elif [ -x "/opt/local/bin/ffmpeg" ]; then
  FFMPEG_ADD_BINARY="--add-binary=/opt/local/bin/ffmpeg:."
fi

# Prepare ffprobe add-binary flag. pydub uses ffprobe separately from ffmpeg.
FFPROBE_TARGET_BIN=""
if [ -x "$FFPROBE_BUNDLE_PATH" ]; then
  echo "  🔍 Using existing canonical ffprobe at $FFPROBE_BUNDLE_PATH"
  FFPROBE_TARGET_BIN="$FFPROBE_BUNDLE_PATH"
fi

if [ -z "$FFPROBE_TARGET_BIN" ] && [ -n "$FFMPEG_TARGET_BIN" ]; then
  FFMPEG_SIBLING_DIR="$(dirname "$FFMPEG_TARGET_BIN")"
  if [ -x "$FFMPEG_SIBLING_DIR/ffprobe" ]; then
    FFPROBE_TARGET_BIN="$FFMPEG_SIBLING_DIR/ffprobe"
  fi
fi

if [ -z "$FFPROBE_TARGET_BIN" ]; then
  while IFS= read -r cand; do
    if [ ! -x "$cand" ]; then
      chmod +x "$cand" 2>/dev/null || true
    fi
    if [ -x "$cand" ]; then
      if command -v lipo >/dev/null 2>&1; then
        CARCHS=$(lipo -archs "$cand" 2>/dev/null || true)
        if echo "$CARCHS" | grep -q "$ARCH_SHORT"; then
          FFPROBE_TARGET_BIN="$cand"
          break
        fi
      else
        FILEOUT=$(file "$cand" 2>/dev/null || true)
        if echo "$FILEOUT" | grep -qi "$ARCH_SHORT"; then
          FFPROBE_TARGET_BIN="$cand"
          break
        fi
      fi
    fi
  done < <(find "$FFMPEG_BUNDLE_DIR" -maxdepth 3 -type f -iname 'ffprobe*' 2>/dev/null)
fi

FFPROBE_ADD_BINARY=""
if [ -x "$FFPROBE_TARGET_BIN" ]; then
  cp -f "$FFPROBE_TARGET_BIN" "$FFPROBE_BUNDLE_PATH" >/dev/null 2>&1 || true
  chmod +x "$FFPROBE_BUNDLE_PATH" || true
  echo "  🔍 Bundling ffprobe from $FFPROBE_TARGET_BIN"
  FFPROBE_ADD_BINARY="--add-binary=$FFPROBE_BUNDLE_PATH:."
elif [ -x "/opt/local/bin/ffprobe" ]; then
  FFPROBE_ADD_BINARY="--add-binary=/opt/local/bin/ffprobe:."
else
  echo "  ⚠️ ffprobe not found; compressed formats may fail to open in the packaged app"
fi

[ -f "history.json" ] || touch "history.json"

"$PYTHON_BIN" -m PyInstaller --windowed --noconfirm --noconsole --onedir \
    --name="AudioChunker" \
    --clean \
    --additional-hooks-dir="$(pwd)/hooks" \
    $ICON_FLAG \
    --version-file="$VERSION_FILE" \
    --osx-bundle-identifier="com.audiochunker.app" \
    --add-data "history.json:." \
  $FFMPEG_ADD_BINARY \
  $FFPROBE_ADD_BINARY \
    --add-data "$PLATFORMS_PLUGIN_PATH:PyQt6/Qt6/plugins/platforms" \
    --add-data "$MULTIMEDIA_PLUGIN_PATH:PyQt6/Qt6/plugins/multimedia" \
    --add-data "$STYLES_PLUGIN_PATH:PyQt6/Qt6/plugins/styles" \
    --add-data "$ICONENGINES_PLUGIN_PATH:PyQt6/Qt6/plugins/iconengines" \
    "${BINARY_FLAGS[@]}" \
    desktop_app.py

# Очистка временного файла версии
rm -f "$VERSION_FILE"

  # Remove any ffmpeg-based multimedia plugin files so Qt can prefer the native darwin backend
  DIST_APP="dist/AudioChunker.app"
  DIST_ONEDIR="dist/AudioChunker"

  for TARGET in "$DIST_APP" "$DIST_ONEDIR"; do
    if [ -d "$TARGET" ]; then
      echo "  ⚠️ Removing ffmpeg multimedia plugin(s) from $TARGET to prefer native darwin backend"
      # Find and remove all occurrences of the ffmpeg media plugin inside the target
      find "$TARGET" -type f -name 'libffmpegmediaplugin.dylib' -print0 | while IFS= read -r -d '' f; do
        echo "    -> removing: $f"
        rm -f "$f" || true
      done

      # Ensure darwin plugin exists in the target; if not, copy it from the PyQt6 install
      DARWIN_FOUND=$(find "$TARGET" -type f -name 'libdarwinmediaplugin.dylib' | head -n1 || true)
      if [ -n "$DARWIN_FOUND" ]; then
        echo "  ✅ Darwin multimedia plugin present in $TARGET: $(basename "$DARWIN_FOUND")"
      else
        echo "  ⚠️ Darwin multimedia plugin not found in $TARGET. Attempting to copy from development install..."
        if [ -d "$MULTIMEDIA_PLUGIN_PATH" ]; then
          if [[ "$TARGET" == *.app ]]; then
            DST="$TARGET/Contents/Frameworks/PyQt6/Qt6/plugins/multimedia"
          else
            DST="$TARGET/_internal/PyQt6/Qt6/plugins/multimedia"
          fi
          mkdir -p "$DST" 2>/dev/null || true
          cp -a "$MULTIMEDIA_PLUGIN_PATH/"*.dylib "$DST/" 2>/dev/null || true
          DARWIN_FOUND=$(find "$TARGET" -type f -name 'libdarwinmediaplugin.dylib' | head -n1 || true)
          if [ -n "$DARWIN_FOUND" ]; then
            echo "  ✅ Copied darwin plugin into $TARGET"
          else
            echo "  ⚠️ Failed to copy darwin plugin into $TARGET; multimedia preview may be unavailable"
          fi
        else
          echo "  ⚠️ Source multimedia plugin path not available: $MULTIMEDIA_PLUGIN_PATH"
        fi
      fi

      # Create compatibility symlinks for FFmpeg libs the plugin expects (best-effort)
      if [[ "$TARGET" == *.app ]]; then
        FWDIR="$TARGET/Contents/Frameworks"
      else
        FWDIR="$TARGET/_internal"
      fi
      if [ -d "$FWDIR" ]; then
        echo "  🔗 Creating compatibility symlinks for FFmpeg libs (if necessary) in $FWDIR..."
        create_link() {
          src=$(ls "$FWDIR/$1"* 2>/dev/null | grep -v "$2" | head -n1 || true)
          if [ -n "$src" ] && [ "$(basename "$src")" != "$2" ]; then
            ln -sf "$(basename "$src")" "$FWDIR/$2" 2>/dev/null || true
            echo "    -> Created $2 -> $(basename "$src")"
          fi
        }

        create_link libavformat libavformat.61.dylib
        create_link libavcodec libavcodec.61.dylib
        create_link libswresample libswresample.5.dylib
        create_link libswscale libswscale.8.dylib
        create_link libavutil libavutil.59.dylib
      fi
    fi
  done

if [ -n "${CODESIGN_IDENTITY:-}" ] && [ -d "dist/AudioChunker.app" ]; then
    ENTITLEMENTS_FILE="${ENTITLEMENTS:-$(pwd)/entitlements.plist}"
    SIGN_OPTS=(--force --timestamp --options runtime --sign "$CODESIGN_IDENTITY")
    if [ -f "$ENTITLEMENTS_FILE" ]; then
        SIGN_OPTS+=(--entitlements "$ENTITLEMENTS_FILE")
        echo "  📋 Using entitlements: $ENTITLEMENTS_FILE"
    fi

    echo "  🔏 Signing dist/AudioChunker.app with $CODESIGN_IDENTITY (inside-out)..."
    rm -rf "dist/AudioChunker.app/Contents/_CodeSignature"

    # Helper: sign a single item, falling back to no-entitlements on failure.
    sign_item() {
        codesign "${SIGN_OPTS[@]}" "$1" 2>/dev/null || \
            codesign --force --timestamp --options runtime --sign "$CODESIGN_IDENTITY" "$1" 2>/dev/null || true
    }

    # 1) Sign every Mach-O *file* inside the bundle (deepest paths first).
    echo "  🔍 Signing Mach-O files (inside-out)..."
    SIGNED_COUNT=0
    while IFS= read -r -d '' binfile; do
        sign_item "$binfile"
        SIGNED_COUNT=$((SIGNED_COUNT + 1))
    done < <(find "dist/AudioChunker.app" -type f -print0 | while IFS= read -r -d '' f; do
        if file "$f" 2>/dev/null | grep -q 'Mach-O'; then
            printf '%s\0' "$f"
        fi
    done | sort -rz)
    echo "  ✅ Signed $SIGNED_COUNT Mach-O files."

    # 2) Sign every .framework bundle (deepest first — inner frameworks before outer).
    echo "  🔍 Signing .framework bundles (inside-out)..."
    FW_COUNT=0
    while IFS= read -r -d '' fw; do
        sign_item "$fw"
        FW_COUNT=$((FW_COUNT + 1))
    done < <(find "dist/AudioChunker.app" -type d -name "*.framework" -print0 | sort -rz)
    echo "  ✅ Signed $FW_COUNT framework bundles."

    # 3) Sign the .app bundle itself (outermost layer — must be last).
    echo "  🔏 Signing the .app bundle..."
    codesign "${SIGN_OPTS[@]}" "dist/AudioChunker.app"

    # 4) Verify the signature.
    echo "  🔍 Verifying signature..."
    if codesign --verify --deep --strict --verbose=2 "dist/AudioChunker.app" 2>&1; then
        echo "  ✅ Signature verification passed."
    else
        echo "  ⚠️  Signature verification reported issues (see above)."
    fi
fi

if [ $? -eq 0 ]; then
    echo "3. Очистка временных файлов сборки..."
    rm -rf build
    rm -f AudioChunker.spec
    
    DIST_DIR="dist/AudioChunker.app"
    if [ -d "$DIST_DIR" ]; then
        echo "  📦 Размер сборки: $(du -sh "$DIST_DIR" | cut -f1)"
        echo "  📋 Bundle ID: com.audiochunker.app"
    fi

    echo ""
    echo "✅ Готово! Ваше приложение собрано."
    echo "Вы найдете файл AudioChunker.app в появившейся папке 'dist'."
    echo "Просто переместите его куда удобно или запустите двойным кликом (возможно, потребуется разрешить запуск в Системных настройках Mac)."
else
    echo "❌ Ошибка при сборке. Проверьте логи выше."
    exit 1
fi

# (Legacy duplicate download block removed — download now handled above via GitHub releases or fallbacks)
