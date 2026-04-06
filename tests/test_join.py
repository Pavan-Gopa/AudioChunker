import os
import pytest
from unittest.mock import patch, MagicMock
from pydub import AudioSegment
from smart_join import smart_join

@pytest.fixture
def temp_dir(tmp_path):
    return str(tmp_path)

@pytest.fixture
def audio_chunks(tmp_path):
    chunk_dir = tmp_path / "chunks"
    chunk_dir.mkdir()
    
    chunks = []
    for i in range(5):
        segment = AudioSegment.silent(duration=500)
        filename = f"chunk_{i:04d}.wav"
        path = str(chunk_dir / filename)
        segment.export(path, format="wav")
        chunks.append(path)
    
    return str(chunk_dir), chunks

def test_smart_join_basic(audio_chunks, temp_dir):
    chunk_dir, _ = audio_chunks
    output_dir = temp_dir
    output_filename = "joined.wav"
    
    result = smart_join(chunk_dir, output_dir, output_filename)
    
    assert result == 0
    output_path = os.path.join(output_dir, output_filename)
    assert os.path.exists(output_path)
    
    joined = AudioSegment.from_file(output_path)
    assert len(joined) == 2500  # 5 chunks * 500ms

def test_smart_join_no_input_dir(temp_dir):
    result = smart_join("nonexistent", temp_dir)
    assert result == -1

def test_smart_join_empty_output_dir(audio_chunks):
    chunk_dir, _ = audio_chunks
    result = smart_join(chunk_dir, "  ")
    assert result == -1

def test_smart_join_no_audio_files(temp_dir):
    empty_dir = temp_dir + "/empty"
    os.makedirs(empty_dir)
    
    result = smart_join(empty_dir, temp_dir)
    assert result == -1

def test_smart_join_handles_mixed_formats(tmp_path, temp_dir):
    chunk_dir = tmp_path / "mixed"
    chunk_dir.mkdir()
    
    formats = [("wav", 500), ("mp3", 500), ("flac", 500)]
    for fmt, duration in formats:
        segment = AudioSegment.silent(duration=duration)
        if fmt == "wav":
            segment.export(str(chunk_dir / f"test.{fmt}"), format=fmt)
        else:
            with patch('pydub.AudioSegment.export') as mock_export:
                mock_export.return_value = None
                segment.export(str(chunk_dir / f"test.{fmt}"), format=fmt)
    
    with patch('pydub.AudioSegment.from_file') as mock_load, \
         patch('subprocess.Popen') as mock_popen:
        mock_load.side_effect = lambda path, *args, **kwargs: AudioSegment.silent(duration=500)
        mock_popen.return_value.communicate.return_value = (b'', b'')
        mock_popen.return_value.returncode = 0
        result = smart_join(str(chunk_dir), temp_dir, "joined.wav")
    assert result == 0
    joined = AudioSegment.from_file(os.path.join(temp_dir, "joined.wav"))
    assert len(joined) == 1500

def test_smart_join_skips_corrupt_file(tmp_path, temp_dir):
    chunk_dir = tmp_path / "corrupt"
    chunk_dir.mkdir()
    
    good = AudioSegment.silent(duration=500)
    good.export(str(chunk_dir / "good.wav"), format="wav")
    
    bad = tmp_path / "bad.wav"
    bad.write_text("not audio")
    
    result = smart_join(str(chunk_dir), temp_dir, "joined.wav")
    assert result == 0
    joined = AudioSegment.from_file(os.path.join(temp_dir, "joined.wav"))
    assert len(joined) == 500

def test_smart_join_sorting(tmp_path, temp_dir):
    chunk_dir = tmp_path / "unsorted"
    chunk_dir.mkdir()
    
    files = ["chunk_0002.wav", "chunk_0000.wav", "chunk_0001.wav"]
    for f in files:
        AudioSegment.silent(duration=500).export(str(chunk_dir / f), format="wav")
    
    with patch('pydub.AudioSegment.from_file') as mock_load:
        mock_load.return_value = AudioSegment.silent(duration=500)
        smart_join(str(chunk_dir), temp_dir)
        
        calls = [call.args[0] for call in mock_load.call_args_list]
        basenames = [os.path.basename(c) for c in calls]
        assert basenames == ["chunk_0000.wav", "chunk_0001.wav", "chunk_0002.wav"]

def test_smart_join_different_output_formats(audio_chunks, temp_dir):
    chunk_dir, _ = audio_chunks
    
    for fmt in ["mp3", "wav", "flac", "ogg"]:
        filename = f"output.{fmt}"
        smart_join(chunk_dir, temp_dir, filename)
        assert os.path.exists(os.path.join(temp_dir, filename))
import os
import pytest
from unittest.mock import patch, MagicMock
from pydub import AudioSegment
from smart_join import smart_join

@pytest.fixture
def temp_dir(tmp_path):
    return str(tmp_path)

@pytest.fixture
def audio_chunks(tmp_path):
    chunk_dir = tmp_path / "chunks"
    chunk_dir.mkdir()
    
    chunks = []
    for i in range(5):
        segment = AudioSegment.silent(duration=500)
        filename = f"chunk_{i:04d}.wav"
        path = str(chunk_dir / filename)
        segment.export(path, format="wav")
        chunks.append(path)
    
    return str(chunk_dir), chunks

def test_smart_join_basic(audio_chunks, temp_dir):
    chunk_dir, _ = audio_chunks
    output_dir = temp_dir
    output_filename = "joined.wav"
    
    result = smart_join(chunk_dir, output_dir, output_filename)
    
    assert result == 0
    output_path = os.path.join(output_dir, output_filename)
    assert os.path.exists(output_path)
    
    joined = AudioSegment.from_file(output_path)
    assert len(joined) == 2500  # 5 chunks * 500ms

def test_smart_join_no_input_dir(temp_dir):
    result = smart_join("nonexistent", temp_dir)
    assert result == -1

def test_smart_join_empty_output_dir(audio_chunks):
    chunk_dir, _ = audio_chunks
    result = smart_join(chunk_dir, "  ")
    assert result == -1

def test_smart_join_no_audio_files(temp_dir):
    empty_dir = temp_dir + "/empty"
    os.makedirs(empty_dir)
    
    result = smart_join(empty_dir, temp_dir)
    assert result == -1

def test_smart_join_handles_mixed_formats(tmp_path, temp_dir):
    chunk_dir = tmp_path / "mixed"
    chunk_dir.mkdir()
    
    formats = [("wav", 500), ("mp3", 500), ("flac", 500)]
    for fmt, duration in formats:
        segment = AudioSegment.silent(duration=duration)
        segment.export(str(chunk_dir / f"test.{fmt}"), format=fmt)
    
    result = smart_join(str(chunk_dir), temp_dir, "joined.wav")
    assert result == 0
    joined = AudioSegment.from_file(os.path.join(temp_dir, "joined.wav"))
    assert len(joined) == 1500

def test_smart_join_skips_corrupt_file(tmp_path, temp_dir):
    chunk_dir = tmp_path / "corrupt"
    chunk_dir.mkdir()
    
    good = AudioSegment.silent(duration=500)
    good.export(str(chunk_dir / "good.wav"), format="wav")
    
    bad = tmp_path / "bad.wav"
    bad.write_text("not audio")
    
    result = smart_join(str(chunk_dir), temp_dir, "joined.wav")
    assert result == 0
    joined = AudioSegment.from_file(os.path.join(temp_dir, "joined.wav"))
    assert len(joined) == 500

def test_smart_join_sorting(tmp_path, temp_dir):
    chunk_dir = tmp_path / "unsorted"
    chunk_dir.mkdir()
    
    files = ["chunk_0002.wav", "chunk_0000.wav", "chunk_0001.wav"]
    for f in files:
        AudioSegment.silent(duration=500).export(str(chunk_dir / f), format="wav")
    
    with patch('pydub.AudioSegment.from_file') as mock_load:
        mock_load.return_value = AudioSegment.silent(duration=500)
        smart_join(str(chunk_dir), temp_dir)
        
        calls = [call.args[0] for call in mock_load.call_args_list]
        basenames = [os.path.basename(c) for c in calls]
        assert basenames == ["chunk_0000.wav", "chunk_0001.wav", "chunk_0002.wav"]

def test_smart_join_different_output_formats(audio_chunks, temp_dir):
    chunk_dir, _ = audio_chunks
    
    for fmt in ["mp3", "wav", "flac", "ogg"]:
        filename = f"output.{fmt}"
        smart_join(chunk_dir, temp_dir, filename)
        assert os.path.exists(os.path.join(temp_dir, filename))
