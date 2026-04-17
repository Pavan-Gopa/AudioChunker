from PyInstaller.utils.hooks.qt import ensure_single_qt_bindings_package

ensure_single_qt_bindings_package("PyQt6")

# Keep this hook minimal. The stock hook queries Qt library info in an isolated
# subprocess, which crashes in this environment and triggers macOS crash
# reporter pop-ups during builds. The application bundles the required Qt
# plugins explicitly in build_app.sh, and imported extension modules pull in the
# frameworks via normal binary dependency analysis.
hiddenimports = [
    "PyQt6.sip",
    "pkgutil",
]

binaries = []
datas = []
