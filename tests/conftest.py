import shutil
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

# Add project root to PYTHONPATH for tests
root = Path(__file__).parent.parent
sys.path.insert(0, str(root))


@pytest.fixture(scope="session", autouse=True)
def setup_test_env():
    # Create test audio files for tests to use
    test_dir = Path("tests/data")
    test_dir.mkdir(parents=True, exist_ok=True)

    from pydub import AudioSegment

    # Create sample files
    formats = ["wav", "mp3", "flac", "ogg", "m4a"]
    for fmt in formats:
        segment = AudioSegment.silent(duration=1000)
        if fmt == "wav":
            segment.export(str(test_dir / f"test.{fmt}"), format=fmt)
        else:
            with patch("subprocess.Popen") as mock_popen:
                mock_popen.return_value.communicate.return_value = (b"", b"")
                mock_popen.return_value.returncode = 0
                segment.export(str(test_dir / f"test.{fmt}"), format=fmt)

    yield

    # Cleanup after tests
    if test_dir.exists():
        shutil.rmtree(test_dir)
