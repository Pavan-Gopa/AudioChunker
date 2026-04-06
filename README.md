# Audio Chunker

A desktop application for slicing audio files into chunks for RVC training, with preview playback and joining capabilities.

## Installation

### System Dependencies

**macOS**
```bash
brew install ffmpeg
```

**Ubuntu/Debian**
```bash
sudo apt-get update
sudo apt-get install ffmpeg
```

**Windows**
Download from https://ffmpeg.org/ and add to PATH

### Python Dependencies

```bash
pip install -r requirements.txt
```

## Usage

```bash
python desktop_app.py
```

## Features

- **Slice**: Automatically detect silences and split audio into chunks
- **Join**: Merge chunks back together with optional segment markers
- **Preview**: Play and preview chunks before joining
- **History**: Remembers your last used paths

## Project Structure

```
├── desktop_app.py       # Main GUI application
├── smart_slice.py       # Slicing logic
├── smart_join.py        # Joining logic
├── requirements.txt     # Dependencies
├── build_app.sh        # Mac .app build script
└── history.json         # Path history (created at runtime)
```

## Development

```bash
# Run tests
pytest tests/
```

```bash
# Run linter
ruff check . --fix
ruff format .
```
