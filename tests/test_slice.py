import os
from unittest.mock import patch

import pytest
from pydub import AudioSegment
from pydub.generators import Sine

from smart_slice import (
    _ENERGY_WINDOW_MS,
    CUT_MODE_HARD,
    CUT_MODE_SOFT,
    _compute_energy_profile,
    _find_safe_cut,
    build_output_folder_name,
    prepare_rvc_dataset,
    resolve_output_folder,
)


@pytest.fixture
def temp_dir(tmp_path):
    output_dir = tmp_path / "output"
    output_dir.mkdir()
    return str(output_dir)


def _speech(dur_ms, gain_db=-6):
    return Sine(440).to_audio_segment(duration=dur_ms).set_frame_rate(16000).set_channels(1).apply_gain(gain_db)


def _build_pattern_audio(pattern):
    total_ms = sum(duration_ms for _kind, duration_ms in pattern)
    audio = AudioSegment.silent(duration=total_ms, frame_rate=16000).set_channels(1)
    position_ms = 0

    for kind, duration_ms in pattern:
        if kind == "speech":
            audio = audio.overlay(_speech(duration_ms), position=position_ms)
        position_ms += duration_ms

    return audio


def _make_speech_audio():
    """Build audio with alternating speech/silence pattern for tests."""
    return _build_pattern_audio(
        [
            ("speech", 2000),
            ("silence", 500),
            ("speech", 2500),
            ("silence", 500),
            ("speech", 2500),
            ("silence", 500),
            ("speech", 1500),
        ]
    )


@pytest.fixture
def mock_audio():
    return _make_speech_audio()


@pytest.fixture
def mock_wav(tmp_path, mock_audio):
    wav = tmp_path / "test.wav"
    mock_audio.export(str(wav), format="wav")
    return str(wav)


# ──────────────────────────── unit tests ─────────────────────────────


def test_output_folder_uses_input_filename_stem():
    source_path = "/tmp/My source file.wav"
    assert build_output_folder_name(source_path) == "My source file"
    assert resolve_output_folder(source_path, "/tmp/ready_files") == "/tmp/ready_files/My source file"


def test_energy_profile_basic():
    audio = AudioSegment.silent(duration=1000)
    profile = _compute_energy_profile(audio, window_ms=50)
    # 1000ms / 50ms = 20 windows
    assert len(profile) == 20
    # All positions should be multiples of 50
    assert all(pos % 50 == 0 for pos, _dbfs in profile)
    # Silent audio should have very low dBFS
    assert all(dbfs <= -60 for _pos, dbfs in profile)


def test_find_safe_cut_prefers_silence():
    """If there is a clear silence region, the cut should land there."""
    audio = _build_pattern_audio(
        [
            ("speech", 3000),
            ("silence", 500),
            ("speech", 3000),
        ]
    )

    profile = _compute_energy_profile(audio, _ENERGY_WINDOW_MS)
    cut, method = _find_safe_cut(
        profile,
        target_ms=3250,  # target is right in the silence
        search_lo_ms=2000,
        search_hi_ms=4500,
        silence_thresh_db=-16,
        min_silence_ms=200,
    )
    # Cut should be inside the silence region (3000-3500 ms)
    assert 2900 <= cut <= 3600, f"Cut at {cut} ms is outside silence region"
    assert method == "silence"


def test_find_safe_cut_extends_search_for_next_valid_pause():
    """If the initial target window has no silence, the search should keep going."""
    audio = _build_pattern_audio(
        [
            ("speech", 6200),
            ("silence", 500),
            ("speech", 2500),
        ]
    )
    profile = _compute_energy_profile(audio, _ENERGY_WINDOW_MS)

    cut, method = _find_safe_cut(
        profile,
        target_ms=4000,
        search_lo_ms=2000,
        search_hi_ms=6000,
        silence_thresh_db=-16,
        min_silence_ms=200,
    )
    assert 6200 <= cut <= 6700, f"Cut at {cut} ms should move to the later silence"
    assert method == "silence-extended"


def test_find_safe_cut_ignores_shallow_voiced_dip():
    """A brief low-level voiced dip must not be treated as a safe pause."""
    quiet_voiced = _speech(300, gain_db=-18)
    audio = AudioSegment.silent(duration=7800, frame_rate=16000).set_channels(1)
    audio = audio.overlay(_speech(3000), position=0)
    audio = audio.overlay(quiet_voiced, position=3000)
    audio = audio.overlay(_speech(3000), position=3300)
    audio = audio.overlay(_speech(1000), position=6800)

    profile = _compute_energy_profile(audio, _ENERGY_WINDOW_MS)
    cut, method = _find_safe_cut(
        profile,
        target_ms=3150,
        search_lo_ms=2500,
        search_hi_ms=3500,
        silence_thresh_db=-16,
        min_silence_ms=200,
    )
    assert 6300 <= cut <= 6800, f"Cut at {cut} ms should skip the voiced dip and use the later true pause"
    assert method == "silence-extended"


def test_soft_mode_accepts_noisy_pause_but_hard_mode_requires_zero():
    noisy_pause = _speech(500, gain_db=-30)
    audio = AudioSegment.silent(duration=8000, frame_rate=16000).set_channels(1)
    audio = audio.overlay(_speech(3000), position=0)
    audio = audio.overlay(noisy_pause, position=3000)
    audio = audio.overlay(_speech(3000), position=3500)
    audio = audio.overlay(_speech(1000), position=7000)

    profile = _compute_energy_profile(audio, _ENERGY_WINDOW_MS)

    soft_cut, soft_method = _find_safe_cut(
        profile,
        target_ms=3250,
        search_lo_ms=2500,
        search_hi_ms=4000,
        silence_thresh_db=-16,
        min_silence_ms=200,
        cut_mode=CUT_MODE_SOFT,
    )
    hard_cut, hard_method = _find_safe_cut(
        profile,
        target_ms=3250,
        search_lo_ms=2500,
        search_hi_ms=4000,
        silence_thresh_db=-16,
        min_silence_ms=200,
        cut_mode=CUT_MODE_HARD,
    )

    assert 3000 <= soft_cut <= 3500
    assert soft_method == "silence"
    assert 6500 <= hard_cut <= 7000
    assert hard_method == "silence-extended"


def test_find_safe_cut_skips_cut_when_no_absolute_silence_exists():
    """Without a real digital-zero pause, the algorithm must refuse to cut."""
    profile = _compute_energy_profile(_speech(5000), _ENERGY_WINDOW_MS)

    cut, method = _find_safe_cut(
        profile,
        target_ms=2500,
        search_lo_ms=1000,
        search_hi_ms=4000,
        silence_thresh_db=-50,  # very low threshold
        min_silence_ms=200,
    )
    assert cut is None
    assert method == "no-silence"


# ──────────────────────── integration tests ──────────────────────────


def test_prepare_rvc_dataset_basic(mock_wav, temp_dir):
    result = prepare_rvc_dataset(
        mock_wav,
        temp_dir,
        target_length_ms=3000,
        silence_thresh=-16,
        min_silence_len=200,
    )
    assert result > 0
    output_dir = resolve_output_folder(mock_wav, temp_dir)
    chunks = sorted(f for f in os.listdir(output_dir) if f.endswith(".wav"))
    assert len(chunks) == result
    assert chunks[0] == "chunk_0000.wav"


def test_prepare_rvc_dataset_uses_nearest_pause_beyond_initial_window(tmp_path, temp_dir):
    audio = _build_pattern_audio(
        [
            ("speech", 6200),
            ("silence", 500),
            ("speech", 2500),
        ]
    )
    wav = tmp_path / "extended_search.wav"
    audio.export(str(wav), format="wav")

    result = prepare_rvc_dataset(
        str(wav),
        temp_dir,
        target_length_ms=4000,
        silence_thresh=-16,
        min_silence_len=200,
    )

    assert result == 2

    output_dir = resolve_output_folder(str(wav), temp_dir)
    first_chunk = AudioSegment.from_file(os.path.join(output_dir, "chunk_0000.wav"))
    assert 6200 <= len(first_chunk) <= 6700


def test_prepare_rvc_dataset_no_file(temp_dir):
    result = prepare_rvc_dataset("nonexistent.wav", temp_dir)
    assert result == -1


def test_prepare_rvc_dataset_unsupported_format(tmp_path):
    test_file = tmp_path / "test.txt"
    test_file.write_text("not audio")
    result = prepare_rvc_dataset(str(test_file), str(tmp_path))
    assert result == -1


def test_prepare_rvc_dataset_empty_output(mock_wav):
    result = prepare_rvc_dataset(mock_wav, "  ")
    assert result == -1


def test_prepare_rvc_dataset_load_error(tmp_path):
    wav = tmp_path / "corrupt.wav"
    wav.write_text("not audio data")
    result = prepare_rvc_dataset(str(wav), str(tmp_path))
    assert result == -1


def test_prepare_rvc_dataset_single_chunk_when_short(tmp_path, temp_dir):
    short = AudioSegment.silent(duration=2000)
    wav = tmp_path / "short.wav"
    short.export(str(wav), format="wav")
    result = prepare_rvc_dataset(str(wav), temp_dir, target_length_ms=10000)
    assert result == 1


def test_prepare_rvc_dataset_trims_edge_silence_when_preserve_disabled(tmp_path):
    audio = _build_pattern_audio(
        [
            ("speech", 1000),
            ("silence", 1000),
            ("speech", 1000),
        ]
    )
    wav = tmp_path / "trim_edges.wav"
    audio.export(str(wav), format="wav")

    preserve_dir = tmp_path / "preserve"
    trim_dir = tmp_path / "trim"
    preserve_dir.mkdir()
    trim_dir.mkdir()

    preserve_count = prepare_rvc_dataset(
        str(wav),
        str(preserve_dir),
        keep_silence=True,
        target_length_ms=1000,
        silence_thresh=-16,
        min_silence_len=200,
        cut_mode=CUT_MODE_HARD,
    )
    trim_count = prepare_rvc_dataset(
        str(wav),
        str(trim_dir),
        keep_silence=100,
        target_length_ms=1000,
        silence_thresh=-16,
        min_silence_len=200,
        cut_mode=CUT_MODE_HARD,
    )

    assert preserve_count == trim_count == 2

    preserved_first = AudioSegment.from_file(
        os.path.join(resolve_output_folder(str(wav), str(preserve_dir)), "chunk_0000.wav")
    )
    trimmed_first = AudioSegment.from_file(
        os.path.join(resolve_output_folder(str(wav), str(trim_dir)), "chunk_0000.wav")
    )

    assert 1450 <= len(preserved_first) <= 1550
    assert 1050 <= len(trimmed_first) <= 1150


def test_prepare_rvc_dataset_refuses_voiced_dips_without_absolute_silence(tmp_path, temp_dir):
    quiet_voiced = _speech(400, gain_db=-18)
    audio = AudioSegment.silent(duration=5400, frame_rate=16000).set_channels(1)
    audio = audio.overlay(_speech(2500), position=0)
    audio = audio.overlay(quiet_voiced, position=2500)
    audio = audio.overlay(_speech(2500), position=2900)

    wav = tmp_path / "no_absolute_pause.wav"
    audio.export(str(wav), format="wav")

    result = prepare_rvc_dataset(
        str(wav),
        temp_dir,
        target_length_ms=2000,
        silence_thresh=-16,
        min_silence_len=200,
    )

    assert result == 1


def test_cuts_avoid_speech_regions(tmp_path, temp_dir):
    """Verify that cuts land in silence, not speech."""
    audio = _build_pattern_audio(
        [
            ("speech", 4000),
            ("silence", 1000),
            ("speech", 4000),
            ("silence", 1000),
            ("speech", 4000),
            ("silence", 1000),
            ("speech", 5000),
        ]
    )

    wav = tmp_path / "speech_silence.wav"
    audio.export(str(wav), format="wav")

    result = prepare_rvc_dataset(
        str(wav),
        temp_dir,
        target_length_ms=5000,
        silence_thresh=-16,
        min_silence_len=200,
    )
    assert result > 1

    output_dir = resolve_output_folder(str(wav), temp_dir)
    chunks_files = sorted(f for f in os.listdir(output_dir) if f.endswith(".wav"))

    # Each chunk's last 200 ms should be relatively quiet (not mid-speech)
    for cf in chunks_files[:-1]:  # skip last — it ends at file boundary
        chunk = AudioSegment.from_file(os.path.join(output_dir, cf))
        tail = chunk[-200:]
        assert tail.dBFS < -10, f"Chunk {cf} ends with high energy ({tail.dBFS:.1f} dBFS) — likely cut mid-speech"


def test_worker_thread_batch_processing(temp_dir):
    from desktop_app import WorkerThread

    wav1 = os.path.join(temp_dir, "test1.wav")
    wav2 = os.path.join(temp_dir, "test2.wav")
    AudioSegment.silent(duration=100).export(wav1, format="wav")
    AudioSegment.silent(duration=100).export(wav2, format="wav")

    batch_list = [wav1, wav2]

    with patch("smart_slice.prepare_rvc_dataset") as mock_slice:
        worker = WorkerThread(
            mock_slice,
            None,
            temp_dir,
            True,
            120000,
            -16,
            400,
            batch_list=batch_list,
        )
        worker.run()

        assert mock_slice.call_count == 2
        assert mock_slice.call_args_list[0][0][0] == wav1
        assert mock_slice.call_args_list[1][0][0] == wav2
