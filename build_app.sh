#!/bin/bash
# Скрипт для сборки Python-приложения в Mac `.app` бандл

echo "1. Установка зависимостей..."
python3 -m pip install -r requirements.txt -q

echo "2. Сборка приложения в .app..."
APP_ICON="icon.icns"
ICON_FLAG=""
if [ -f "$APP_ICON" ]; then
    ICON_FLAG="--icon=$APP_ICON"
    echo "  🎨 Иконка найдена: $APP_ICON"
fi

python3 -m PyInstaller --windowed --noconfirm --noconsole --onefile \
    --name="AudioChunker" \
    --clean \
    $ICON_FLAG \
    --add-data "history.json:." \
    desktop_app.py

if [ $? -eq 0 ]; then
    echo "3. Очистка временных файлов сборки..."
    rm -rf build
    rm -f AudioChunker.spec
    
    DIST_DIR="dist/AudioChunker.app"
    if [ -d "$DIST_DIR" ]; then
        echo "  📦 Размер сборки: $(du -sh "$DIST_DIR" | cut -f1)"
    fi

    echo ""
    echo "✅ Готово! Ваше приложение собрано."
    echo "Вы найдете файл AudioChunker.app в появившейся папке 'dist'."
    echo "Просто переместите его куда удобно или запустите двойным кликом (возможно, потребуется разрешить запуск в Системных настройках Mac)."
else
    echo "❌ Ошибка при сборке. Проверьте логи выше."
    exit 1
fi
