import os
import pytest
from unittest.mock import patch, MagicMock
from pydub import AudioSegment
from smart_slice import prepare_rvc_dataset

@pytest.fixture
def mock_audio():
    # Create a 5-second base audio
    audio = AudioSegment.silent(duration=5000)
    
    # Create "content" segments (loud enough to not be silence)
    def make_content(duration_ms):
        # Use a loud sine wave instead of silence
        return AudioSegment.silent(duration=duration_ms).set_frame_rate(44100).set_channels(1).set_sample_width(2).apply_gain(20)
    
    # Overlay content at specific positions with gaps between
    # Chunk 1: 500-1500ms
    audio = audio.overlay(make_content(1000), position=500)
    # Chunk 2: 2000-3000ms
    audio = audio.overlay(make_content(1000), position=2000)
    # Chunk 3: 3500-4500ms
    audio = audio.overlay(make_content(1000), position=3500)
    
    return audio

@pytest.fixture
def temp_dir(tmp_path):
    return str(tmp_path)

@pytest.fixture
def mock_wav(tmp_path, mock_audio):
    wav = tmp_path / "test.wav"
    mock_audio.export(str(wav), format="wav")
    return str(wav)

def test_prepare_rvc_dataset_basic(mock_wav, temp_dir):
    with patch('pydub.silence.split_on_silence') as mock_split:
        mock_chunk = AudioSegment.silent(duration=1000)
        mock_split.return_value = [mock_chunk, mock_chunk, mock_chunk]
        
        prepare_rvc_dataset(mock_wav, temp_dir)
        
        assert os.path.exists(temp_dir)
        chunks = sorted([f for f in os.listdir(temp_dir) if f.endswith('.wav')])
        assert len(chunks) == 3
        assert chunks[0] == "chunk_0000.wav"
        assert chunks[-1] == "chunk_0002.wav"

def test_prepare_rvc_dataset_no_file(temp_dir):
    with patch('builtins.print') as mock_print:
        prepare_rvc_dataset("nonexistent.wav", temp_dir)
        mock_print.assert_any_call("❌ Error: Input file not found: nonexistent.wav")

def test_prepare_rvc_dataset_unsupported_format(temp_dir):
    # Create a file with unsupported format
    test_file = temp_dir / "test.txt"
    test_file.write_text("not audio")
    
    with patch('builtins.print') as mock_print:
        prepare_rvc_dataset(str(test_file), temp_dir)
        # The error message must match exactly what smart_slice.py prints
        mock_print.assert_any_call("❌ Error: Unsupported audio format. Use: .wav, .mp3, .m4a, .flac, .ogg, .mp4")

def test_prepare_rvc_dataset_empty_output(mock_wav):
    with patch('builtins.print') as mock_print:
        prepare_rvc_dataset(mock_wav, "  ")
        mock_print.assert_any_call("❌ Error: Output directory cannot be empty")

def test_prepare_rvc_dataset_load_error(tmp_path):
    wav = tmp_path / "corrupt.wav"
    wav.write_text("not audio data")
    
    with patch('builtins.print') as mock_print:
        prepare_rvc_dataset(str(wav), str(tmp_path))
        assert any("Error loading audio" in str(call) for call in mock_print.call_args_list)

def test_prepare_rvc_dataset_stitching(mock_wav, temp_dir):
    with patch('pydub.silence.split_on_silence') as mock_split:
        chunk1 = AudioSegment.silent(duration=500)
        chunk2 = AudioSegment.silent(duration=500)
        chunk3 = AudioSegment.silent(duration=1000)
        mock_split.return_value = [chunk1, chunk2, chunk3]
        
        prepare_rvc_dataset(mock_wav, temp_dir, target_length_ms=800)
        
        chunks = sorted([f for f in os.listdir(temp_dir) if f.endswith('.wav')])
        assert len(chunks) == 2
        assert chunks[0] == "chunk_0000.wav"
        assert chunks[1] == "chunk_0001.wav"

def test_prepare_rvc_dataset_parameters_passed(mock_wav, temp_dir):
    with patch('pydub.silence.split_on_silence') as mock_split:
        mock_split.return_value = []
        
        prepare_rvc_dataset(
            mock_wav, temp_dir, 
            keep_silence=False, 
            target_length_ms=60000, 
            silence_thresh=-24, 
            min_silence_len=300
        )
        
        mock_split.assert_called_once()
        args, kwargs = mock_split.call_args
        assert kwargs['min_silence_len'] == 300
        assert kwargs['silence_thresh'] == -24
        assert kwargs['keep_silence'] is False

def test_prepare_rvc_dataset_no_chunks_found(mock_wav, temp_dir):
    with patch('pydub.silence.split_on_silence') as mock_split:
        mock_split.return_value = []
        
        prepare_rvc_dataset(mock_wav, temp_dir)
        
        assert os.path.exists(temp_dir)
        assert len(os.listdir(temp_dir)) == 0
import os
import pytest
from unittest.mock import patch, MagicMock
from pydub import AudioSegment
from smart_slice import prepare_rvc_dataset

@pytest.fixture
def mock_audio():
    audio = AudioSegment.silent(duration=5000)
    audio = audio.overlay(AudioSegment.sin(440, duration=1000), position=500)
    audio = audio.overlay(AudioSegment.sin(440, duration=1000), position=2500)
    audio = audio.overlay(AudioSegment.sin(440, duration=1000), position=4000)
    return audio

@pytest.fixture
def temp_dir(tmp_path):
    return str(tmp_path)

@pytest.fixture
def mock_wav(tmp_path, mock_audio):
    wav = tmp_path / "test.wav"
    mock_audio.export(str(wav), format="wav")
    return str(wav)

def test_prepare_rvc_dataset_basic(mock_wav, temp_dir):
    with patch('pydub.silence.split_on_silence') as mock_split:
        mock_chunk = AudioSegment.silent(duration=1000)
        mock_split.return_value = [mock_chunk, mock_chunk, mock_chunk]
        
        prepare_rvc_dataset(mock_wav, temp_dir)
        
        assert os.path.exists(temp_dir)
        chunks = sorted([f for f in os.listdir(temp_dir) if f.endswith('.wav')])
        assert len(chunks) == 3
        assert chunks[0] == "chunk_0000.wav"
        assert chunks[-1] == "chunk_0002.wav"

def test_prepare_rvc_dataset_no_file(temp_dir):
    with patch('builtins.print') as mock_print:
        prepare_rvc_dataset("nonexistent.wav", temp_dir)
        mock_print.assert_any_call("❌ Error: Input file not found: nonexistent.wav")

def test_prepare_rvc_dataset_unsupported_format(temp_dir):
    with patch('builtins.print') as mock_print:
        prepare_rvc_dataset("test.txt", temp_dir)
        mock_print.assert_any_call("❌ Error: Unsupported audio format. Use: .wav, .mp3, .m4a, .flac, .ogg, .mp4")

def test_prepare_rvc_dataset_empty_output(mock_wav):
    with patch('builtins.print') as mock_print:
        prepare_rvc_dataset(mock_wav, "  ")
        mock_print.assert_any_call("❌ Error: Output directory cannot be empty")

def test_prepare_rvc_dataset_load_error(tmp_path):
    wav = tmp_path / "corrupt.wav"
    wav.write_text("not audio data")
    
    with patch('builtins.print') as mock_print:
        prepare_rvc_dataset(str(wav), str(tmp_path))
        assert any("Error loading audio" in str(call) for call in mock_print.call_args_list)

def test_prepare_rvc_dataset_stitching(mock_wav, temp_dir):
    with patch('pydub.silence.split_on_silence') as mock_split:
        chunk1 = AudioSegment.silent(duration=500)
        chunk2 = AudioSegment.silent(duration=500)
        chunk3 = AudioSegment.silent(duration=1000)
        mock_split.return_value = [chunk1, chunk2, chunk3]
        
        prepare_rvc_dataset(mock_wav, temp_dir, target_length_ms=800)
        
        chunks = sorted([f for f in os.listdir(temp_dir) if f.endswith('.wav')])
        assert len(chunks) == 2
        assert chunks[0] == "chunk_0000.wav"
        assert chunks[1] == "chunk_0001.wav"

def test_prepare_rvc_dataset_parameters_passed(mock_wav, temp_dir):
    with patch('pydub.silence.split_on_silence') as mock_split:
        mock_split.return_value = []
        
        prepare_rvc_dataset(
            mock_wav, temp_dir, 
            keep_silence=False, 
            target_length_ms=60000, 
            silence_thresh=-24, 
            min_silence_len=300
        )
        
        mock_split.assert_called_once()
        args, kwargs = mock_split.call_args
        assert kwargs['min_silence_len'] == 300
        assert kwargs['silence_thresh'] == -24
        assert kwargs['keep_silence'] is False

def test_prepare_rvc_dataset_no_chunks_found(mock_wav, temp_dir):
    with patch('pydub.silence.split_on_silence') as mock_split:
        mock_split.return_value = []
        
        prepare_rvc_dataset(mock_wav, temp_dir)
        
        assert os.path.exists(temp_dir)
        assert len(os.listdir(temp_dir)) == 0
