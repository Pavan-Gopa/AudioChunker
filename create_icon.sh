#!/bin/bash
set -e  # Exit on any error

# Create base icon
python3 -c "from PIL import Image; img = Image.new('RGBA', (1024, 1024), color = (137, 180, 250, 255)); img.save('icon.png')" || {
    echo "Failed to create base icon"
    exit 1
}

# Create iconset directory
mkdir -p icon.iconset || {
    echo "Failed to create iconset directory"
    exit 1
}

# Generate all required icon sizes
for size in 16 32 64 128 256 512 1024; do
    sips -z $size $size icon.png --out icon.iconset/icon_${size}x${size}.png || {
        echo "Failed to generate ${size}x${size} icon"
        exit 1
    }
done

# Create ICNS file
iconutil -c icns icon.iconset -o icon.icns || {
    echo "Failed to create ICNS file"
    exit 1
}

# Cleanup
rm -rf icon.iconset icon.png

echo "Successfully created icon.icns"