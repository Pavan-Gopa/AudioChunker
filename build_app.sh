#!/bin/bash
# Скрипт для сборки Python-приложения в Mac `.app` бандл

echo "1. Установка зависимостей..."
python3 -m pip install -r requirements.txt -q

echo "2. Сборка приложения в .app..."
python3 -m PyInstaller --windowed --noconfirm --noconsole --onefile --name="AudioChunker" desktop_app.py

if [ $? -eq 0 ]; then
    echo "3. Очистка временных файлов сборки..."
    rm -rf build
    rm AudioChunker.spec

    echo ""
    echo "✅ Готово! Ваше приложение собрано."
    echo "Вы найдете файл AudioChunker.app в появившейся папке 'dist'."
    echo "Просто переместите его куда удобно или запустите двойным кликом (возможно, потребуется разрешить запуск в Системных настройках Mac)."
else
    echo "❌ Ошибка при сборке. Проверьте логи выше."
fi
