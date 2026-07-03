import os
import struct
from pathlib import Path
from unittest.mock import patch

import pytest
from pydub import AudioSegment

from smart_join import build_output_folder_name, resolve_output_folder, smart_join


def _read_wav_markers(path):
    with open(path, "rb") as f:
        data = f.read()

    cue_offsets = []
    labels = []
    offset = 12

    while offset + 8 <= len(data):
        chunk_id = data[offset : offset + 4]
        chunk_size = struct.unpack("<I", data[offset + 4 : offset + 8])[0]
        chunk_data = data[offset + 8 : offset + 8 + chunk_size]

        if chunk_id == b"cue ":
            cue_count = struct.unpack("<I", chunk_data[:4])[0]
            for index in range(cue_count):
                entry_offset = 4 + (24 * index)
                entry = struct.unpack("<II4sIII", chunk_data[entry_offset : entry_offset + 24])
                cue_offsets.append(entry[5])
        elif chunk_id == b"LIST" and chunk_data[:4] == b"adtl":
            sub_offset = 4
            while sub_offset + 8 <= len(chunk_data):
                sub_id = chunk_data[sub_offset : sub_offset + 4]
                sub_size = struct.unpack("<I", chunk_data[sub_offset + 4 : sub_offset + 8])[0]
                sub_data = chunk_data[sub_offset + 8 : sub_offset + 8 + sub_size]
                if sub_id == b"labl":
                    labels.append(sub_data[4:].rstrip(b"\x00").decode("utf-8", errors="replace"))
                sub_offset += 8 + sub_size + (sub_size % 2)

        offset += 8 + chunk_size + (chunk_size % 2)

    return cue_offsets, labels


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
    output_path = os.path.join(resolve_output_folder(chunk_dir, output_dir), output_filename)
    assert os.path.exists(output_path)

    joined = AudioSegment.from_file(output_path)
    assert len(joined) == 2500  # 5 chunks * 500ms


def test_join_output_folder_uses_chunk_folder_name():
    chunk_dir = "/tmp/ready_files/Demo Source"
    assert build_output_folder_name(chunk_dir) == "Demo Source"
    assert resolve_output_folder(chunk_dir, "/tmp/exports") == "/tmp/exports/Demo Source"


def test_smart_join_writes_output_and_edls_into_source_named_folder(audio_chunks, temp_dir):
    chunk_dir, _ = audio_chunks

    result = smart_join(chunk_dir, temp_dir, "joined.wav", add_markers=True)

    assert result == 0
    final_output_dir = resolve_output_folder(chunk_dir, temp_dir)
    assert os.path.exists(os.path.join(final_output_dir, "joined.wav"))
    assert os.path.exists(os.path.join(final_output_dir, "joined.resolve_markers_24fps.edl"))
    assert os.path.exists(os.path.join(final_output_dir, "joined.resolve_markers_25fps.edl"))
    assert os.path.exists(os.path.join(final_output_dir, "joined.resolve_markers_30fps.edl"))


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
            (chunk_dir / f"test.{fmt}").write_bytes(b"mock audio")

    with patch("pydub.AudioSegment.from_file") as mock_load, patch("subprocess.Popen") as mock_popen:
        mock_load.side_effect = lambda path, *args, **kwargs: AudioSegment.silent(duration=500)
        mock_popen.return_value.communicate.return_value = (b"", b"")
        mock_popen.return_value.returncode = 0
        result = smart_join(str(chunk_dir), temp_dir, "joined.wav")
    assert result == 0
    joined = AudioSegment.from_file(os.path.join(resolve_output_folder(str(chunk_dir), temp_dir), "joined.wav"))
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
    joined = AudioSegment.from_file(os.path.join(resolve_output_folder(str(chunk_dir), temp_dir), "joined.wav"))
    assert len(joined) == 500


def test_smart_join_sorting(tmp_path, temp_dir):
    chunk_dir = tmp_path / "unsorted"
    chunk_dir.mkdir()

    files = ["chunk_0002.wav", "chunk_0000.wav", "chunk_0001.wav"]
    for f in files:
        AudioSegment.silent(duration=500).export(str(chunk_dir / f), format="wav")

    with patch("pydub.AudioSegment.from_file") as mock_load:
        mock_load.return_value = AudioSegment.silent(duration=500)
        smart_join(str(chunk_dir), temp_dir)

        calls = [call.args[0] for call in mock_load.call_args_list]
        basenames = [os.path.basename(c) for c in calls]
        assert basenames == ["chunk_0000.wav", "chunk_0001.wav", "chunk_0002.wav"]


def test_smart_join_different_output_formats(audio_chunks, temp_dir):
    chunk_dir, _ = audio_chunks

    for fmt in ["mp3", "wav", "flac", "ogg"]:
        filename = f"output.{fmt}"
        if fmt == "wav":
            smart_join(chunk_dir, temp_dir, filename)
        else:
            with patch.object(AudioSegment, "export", autospec=True) as mock_export:
                mock_export.side_effect = lambda _segment, out_f, *args, **kwargs: Path(out_f).write_bytes(
                    b"mock encoded audio"
                )
                smart_join(chunk_dir, temp_dir, filename)
        assert os.path.exists(os.path.join(resolve_output_folder(chunk_dir, temp_dir), filename))


def test_smart_join_embeds_wav_segment_markers(tmp_path, temp_dir):
    chunk_dir = tmp_path / "markers"
    chunk_dir.mkdir()

    durations = [500, 500, 500]
    frame_rate = 48000
    for index, duration in enumerate(durations):
        segment = AudioSegment.silent(duration=duration, frame_rate=frame_rate)
        segment.export(chunk_dir / f"chunk_{index:04d}.wav", format="wav")

    result = smart_join(str(chunk_dir), temp_dir, "joined.wav", add_markers=True)

    assert result == 0
    final_output_dir = resolve_output_folder(str(chunk_dir), temp_dir)
    cue_offsets, labels = _read_wav_markers(os.path.join(final_output_dir, "joined.wav"))
    assert cue_offsets == [0, 24000, 48000]
    assert labels == ["chunk_0000", "chunk_0001", "chunk_0002"]
    assert os.path.exists(os.path.join(final_output_dir, "joined.resolve_markers_24fps.edl"))
    assert os.path.exists(os.path.join(final_output_dir, "joined.resolve_markers_25fps.edl"))
    assert os.path.exists(os.path.join(final_output_dir, "joined.resolve_markers_30fps.edl"))


def test_smart_join_writes_resolve_marker_edl_content(tmp_path, temp_dir):
    chunk_dir = tmp_path / "resolve_markers"
    chunk_dir.mkdir()

    for index in range(2):
        segment = AudioSegment.silent(duration=1000, frame_rate=48000)
        segment.export(chunk_dir / f"chunk_{index:04d}.wav", format="wav")

    result = smart_join(str(chunk_dir), temp_dir, "joined.wav", add_markers=True)

    assert result == 0
    edl_path = os.path.join(resolve_output_folder(str(chunk_dir), temp_dir), "joined.resolve_markers_25fps.edl")
    with open(edl_path, encoding="ascii") as f:
        edl_text = f.read()
    assert "TITLE: AudioChunker Markers" in edl_text
    assert "001  001      V     C        01:00:00:00 01:00:00:01 01:00:00:00 01:00:00:01" in edl_text
    assert "002  001      V     C        01:00:01:00 01:00:01:01 01:00:01:00 01:00:01:01" in edl_text
    assert "chunk_0000" in edl_text
    assert "chunk_0001" in edl_text


def test_smart_join_skips_wav_segment_markers_when_disabled(tmp_path, temp_dir):
    chunk_dir = tmp_path / "markers_disabled"
    chunk_dir.mkdir()

    for index in range(2):
        segment = AudioSegment.silent(duration=500, frame_rate=48000)
        segment.export(chunk_dir / f"chunk_{index:04d}.wav", format="wav")

    result = smart_join(str(chunk_dir), temp_dir, "joined.wav", add_markers=False)

    assert result == 0
    cue_offsets, labels = _read_wav_markers(os.path.join(resolve_output_folder(str(chunk_dir), temp_dir), "joined.wav"))
    assert cue_offsets == []
    assert labels == []


def test_smart_join_no_output_filename(audio_chunks, temp_dir):
    chunk_dir, _ = audio_chunks
    with pytest.raises(IsADirectoryError):
        smart_join(chunk_dir, temp_dir, "")
