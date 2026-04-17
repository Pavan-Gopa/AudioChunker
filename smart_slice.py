import math
import os

from pydub import AudioSegment

from logger_config import get_logger

logger = get_logger(__name__)
AUDIO_EXTENSIONS = (".wav", ".mp3", ".m4a", ".flac", ".ogg", ".mp4")
CUT_MODE_SOFT = "soft"
CUT_MODE_HARD = "hard"

# How far (as fraction of target_length) to search for a quiet cut point.
# 0.5 means ±50 % of target chunk length.
_SEARCH_RADIUS_FRACTION = 0.5

# Energy-analysis window in milliseconds.
_ENERGY_WINDOW_MS = 20

# Soft mode still needs a deeper quiet core, not just a brief dip in loudness.
_SOFT_SILENCE_CORE_DB_MARGIN = 6

# Require a real digital-zero core before allowing a cut.
_DIGITAL_SILENCE_DBFS = -119.0
_MIN_ABSOLUTE_SILENCE_MS = 400


def build_output_folder_name(input_file):
    input_name = os.path.basename(input_file)
    stem, _ = os.path.splitext(input_name)
    return stem.strip() or "untitled_audio"


def resolve_output_folder(input_file, output_dir):
    return os.path.join(output_dir, build_output_folder_name(input_file))


def clear_previous_chunks(folder):
    for entry in os.listdir(folder):
        entry_path = os.path.join(folder, entry)
        if not os.path.isfile(entry_path):
            continue
        if entry.lower().startswith("chunk_") and entry.lower().endswith(AUDIO_EXTENSIONS):
            try:
                os.remove(entry_path)
            except OSError as exc:
                logger.warning("Failed to remove stale chunk file %s: %s", entry_path, exc)


def _normalize_cut_mode(cut_mode):
    mode = (cut_mode or CUT_MODE_SOFT).strip().lower()
    if mode in (CUT_MODE_SOFT, CUT_MODE_HARD):
        return mode

    logger.warning("Unknown cut mode %r; defaulting to %s.", cut_mode, CUT_MODE_SOFT)
    return CUT_MODE_SOFT


# ─────────────────────────────────────────────────────────────────────
#  Energy helpers
# ─────────────────────────────────────────────────────────────────────


def _compute_energy_profile(audio, window_ms=_ENERGY_WINDOW_MS):
    """Return a list of (position_ms, dBFS) across the whole audio."""
    profile = []
    audio_len = len(audio)
    for pos in range(0, audio_len, window_ms):
        seg = audio[pos : pos + window_ms]
        if len(seg) < window_ms // 2:
            break
        # rms == 0 → digital silence, map to a very low dBFS
        dbfs = seg.dBFS if seg.rms > 0 else -120.0
        profile.append((pos, dbfs))
    return profile


def _required_core_ms(min_silence_ms, cut_mode, window_ms):
    if cut_mode == CUT_MODE_HARD:
        return max(min_silence_ms, _MIN_ABSOLUTE_SILENCE_MS)
    return max(min_silence_ms, window_ms * 6)


def _core_threshold_db(silence_thresh_db, cut_mode):
    if cut_mode == CUT_MODE_HARD:
        return _DIGITAL_SILENCE_DBFS
    return silence_thresh_db - _SOFT_SILENCE_CORE_DB_MARGIN


def _edge_trim_threshold_db(silence_thresh_db, cut_mode):
    if cut_mode == CUT_MODE_HARD:
        return _DIGITAL_SILENCE_DBFS
    return silence_thresh_db


def _threshold_runs(windows, threshold_db, window_ms):
    runs = []
    run_start = None
    last_pos = None

    for pos, dbfs in windows:
        if dbfs <= threshold_db:
            if run_start is None:
                run_start = pos
            last_pos = pos
            continue

        if run_start is not None and last_pos is not None:
            runs.append((run_start, last_pos + window_ms))
            run_start = None
            last_pos = None

    if run_start is not None and last_pos is not None:
        runs.append((run_start, last_pos + window_ms))

    return runs


def _detect_leading_silence(audio, threshold_db, window_ms=_ENERGY_WINDOW_MS):
    silence_ms = 0

    for pos in range(0, len(audio), window_ms):
        seg = audio[pos : pos + window_ms]
        if len(seg) < max(1, window_ms // 2):
            break

        dbfs = seg.dBFS if seg.rms > 0 else -120.0
        if dbfs <= threshold_db:
            silence_ms = pos + len(seg)
            continue
        break

    return min(silence_ms, len(audio))


def _detect_trailing_silence(audio, threshold_db, window_ms=_ENERGY_WINDOW_MS):
    silence_ms = 0

    for pos in range(len(audio), 0, -window_ms):
        start = max(0, pos - window_ms)
        seg = audio[start:pos]
        if len(seg) < max(1, window_ms // 2):
            continue

        dbfs = seg.dBFS if seg.rms > 0 else -120.0
        if dbfs <= threshold_db:
            silence_ms += len(seg)
            continue
        break

    return min(silence_ms, len(audio))


def _limit_edge_silence(chunk, max_keep_ms, threshold_db, trim_leading, trim_trailing):
    if max_keep_ms is None:
        return chunk

    start_ms = 0
    end_ms = len(chunk)

    if trim_leading:
        leading_silence_ms = _detect_leading_silence(chunk, threshold_db)
        start_ms = min(len(chunk), max(0, leading_silence_ms - max_keep_ms))

    if trim_trailing:
        trailing_silence_ms = _detect_trailing_silence(chunk, threshold_db)
        end_ms = max(start_ms, len(chunk) - max(0, trailing_silence_ms - max_keep_ms))

    return chunk[start_ms:end_ms]


def _core_runs(windows, silence_thresh_db, min_silence_ms, cut_mode, window_ms):
    required_ms = _required_core_ms(min_silence_ms, cut_mode, window_ms)
    runs = _threshold_runs(windows, _core_threshold_db(silence_thresh_db, cut_mode), window_ms)
    return [run for run in runs if run[1] - run[0] >= required_ms]


def _find_silence_regions(
    profile,
    silence_thresh_db,
    min_silence_ms,
    cut_mode=CUT_MODE_SOFT,
    window_ms=_ENERGY_WINDOW_MS,
):
    """Return qualifying silence intervals as ``(start_ms, end_ms)`` tuples."""
    if not profile:
        return []

    min_windows = max(1, math.ceil(min_silence_ms / window_ms))
    silent_mask = [dbfs < silence_thresh_db for (_pos, dbfs) in profile]
    regions = []

    run_start = None
    for idx, is_silent in enumerate(silent_mask):
        if is_silent and run_start is None:
            run_start = idx
            continue

        if is_silent or run_start is None:
            continue

        run_len = idx - run_start
        if run_len >= min_windows:
            run_windows = profile[run_start:idx]
            if _core_runs(run_windows, silence_thresh_db, min_silence_ms, cut_mode, window_ms):
                start_ms = profile[run_start][0]
                end_ms = profile[idx - 1][0] + window_ms
                regions.append((start_ms, end_ms))
        run_start = None

    if run_start is not None:
        run_len = len(silent_mask) - run_start
        if run_len >= min_windows:
            run_windows = profile[run_start:]
            if _core_runs(run_windows, silence_thresh_db, min_silence_ms, cut_mode, window_ms):
                start_ms = profile[run_start][0]
                end_ms = profile[-1][0] + window_ms
                regions.append((start_ms, end_ms))

    return regions


def _distance_to_region(region, target_ms):
    start_ms, end_ms = region
    if start_ms <= target_ms <= end_ms:
        return 0
    if target_ms < start_ms:
        return start_ms - target_ms
    return target_ms - end_ms


def _pick_cut_from_region(
    profile,
    region,
    target_ms,
    silence_thresh_db,
    min_silence_ms,
    cut_mode=CUT_MODE_SOFT,
    window_ms=_ENERGY_WINDOW_MS,
):
    """Pick the center of the best qualifying core inside the region."""
    start_ms, end_ms = region
    guard_ms = min(window_ms, max(0, (end_ms - start_ms) // 2))
    safe_start = start_ms + guard_ms
    safe_end = end_ms - guard_ms

    if safe_start > safe_end:
        return (start_ms + end_ms) // 2

    window = [(pos, dbfs) for pos, dbfs in profile if safe_start <= pos <= safe_end]
    if not window:
        return None

    core_runs = _core_runs(window, silence_thresh_db, min_silence_ms, cut_mode, window_ms)
    if not core_runs:
        return None

    core_runs.sort(
        key=lambda run: (
            -(run[1] - run[0]),
            abs(((run[0] + run[1]) // 2) - target_ms),
            run[0],
        )
    )
    best_run = core_runs[0]
    return (best_run[0] + best_run[1]) // 2


def _best_region_key(region, target_ms):
    centre_ms = (region[0] + region[1]) / 2.0
    is_earlier = region[1] < target_ms
    # Prefer the later pause when two candidates are equally close.
    return (_distance_to_region(region, target_ms), 1 if is_earlier else 0, abs(centre_ms - target_ms))


def _find_safe_cut(
    profile,
    target_ms,
    search_lo_ms,
    search_hi_ms,
    silence_thresh_db,
    min_silence_ms,
    cut_mode=CUT_MODE_SOFT,
    cursor_ms=0,
    silence_regions=None,
    window_ms=_ENERGY_WINDOW_MS,
):
    """Find the nearest valid cut according to the selected cut mode."""
    if silence_regions is None:
        silence_regions = _find_silence_regions(
            profile,
            silence_thresh_db,
            min_silence_ms,
            cut_mode,
            window_ms,
        )

    upcoming_regions = [region for region in silence_regions if region[0] > cursor_ms + window_ms]
    nearby_regions = [region for region in upcoming_regions if region[0] <= search_hi_ms and region[1] >= search_lo_ms]

    if nearby_regions:
        best_region = min(nearby_regions, key=lambda region: _best_region_key(region, target_ms))
        cut = _pick_cut_from_region(
            profile,
            best_region,
            target_ms,
            silence_thresh_db,
            min_silence_ms,
            cut_mode,
            window_ms,
        )
        if cut is not None:
            return cut, "silence"

    if upcoming_regions:
        best_region = min(upcoming_regions, key=lambda region: _best_region_key(region, target_ms))
        cut = _pick_cut_from_region(
            profile,
            best_region,
            target_ms,
            silence_thresh_db,
            min_silence_ms,
            cut_mode,
            window_ms,
        )
        if cut is not None:
            return cut, "silence-extended"

    return None, "no-silence"


# ─────────────────────────────────────────────────────────────────────
#  Main entry point
# ─────────────────────────────────────────────────────────────────────


def prepare_rvc_dataset(
    input_file,
    output_dir,
    keep_silence=True,
    target_length_ms=120000,
    silence_thresh=-16,
    min_silence_len=400,
    cut_mode=CUT_MODE_SOFT,
):
    cut_mode = _normalize_cut_mode(cut_mode)

    if not input_file.lower().endswith(AUDIO_EXTENSIONS):
        logger.error(f"Unsupported audio format. Use: {', '.join(AUDIO_EXTENSIONS)}")
        return -1

    if not input_file or not os.path.exists(input_file):
        logger.error(f"Input file not found: {input_file}")
        return -1

    if not output_dir.strip():
        logger.error("Output directory cannot be empty")
        return -1

    try:
        audio = AudioSegment.from_file(input_file)
    except Exception as e:
        logger.exception(f"Error loading audio: {e}")
        return -1

    audio_length = len(audio)  # ms
    logger.info(
        "Audio loaded: %.1f s (dBFS=%.1f). Cut mode=%s, preserve_silence=%s, thresh=%d dB, min_len=%d ms, core>=%d ms, target≈%d s",
        audio_length / 1000.0,
        audio.dBFS if audio.rms > 0 else -120.0,
        cut_mode,
        "full" if keep_silence is True else f"<= {int(keep_silence)} ms",
        silence_thresh,
        min_silence_len,
        _required_core_ms(min_silence_len, cut_mode, _ENERGY_WINDOW_MS),
        target_length_ms // 1000,
    )

    # ── Step 1: build energy profile of the whole file ────────────────
    logger.info("Building energy profile (window=%d ms)...", _ENERGY_WINDOW_MS)
    profile = _compute_energy_profile(audio, _ENERGY_WINDOW_MS)
    logger.info("Energy profile: %d windows computed.", len(profile))
    silence_regions = _find_silence_regions(profile, silence_thresh, min_silence_len, cut_mode, _ENERGY_WINDOW_MS)
    logger.info("Detected %d qualifying silence regions.", len(silence_regions))

    # Quick stats for debugging
    if profile:
        dbfs_values = [d for (_, d) in profile]
        logger.info(
            "Energy range: min=%.1f dB, max=%.1f dB, median≈%.1f dB",
            min(dbfs_values),
            max(dbfs_values),
            sorted(dbfs_values)[len(dbfs_values) // 2],
        )

    # ── Step 2: compute safe cut points ───────────────────────────────
    if audio_length <= target_length_ms:
        cut_points = []
        logger.info("Audio shorter than target — no cuts needed.")
    else:
        search_radius = int(target_length_ms * _SEARCH_RADIUS_FRACTION)
        cut_points = []
        cut_methods = []
        cursor = 0

        while cursor + target_length_ms < audio_length:
            remaining_regions = [region for region in silence_regions if region[0] > cursor + _ENERGY_WINDOW_MS]
            if not remaining_regions:
                logger.info(
                    "No qualifying silence remains after %.1f s; leaving the tail unsplit.",
                    cursor / 1000.0,
                )
                break

            ideal_cut = cursor + target_length_ms
            s_lo = max(cursor + 1, ideal_cut - search_radius)
            s_hi = min(audio_length - 1, ideal_cut + search_radius)

            cut, method = _find_safe_cut(
                profile,
                ideal_cut,
                s_lo,
                s_hi,
                silence_thresh,
                min_silence_len,
                cut_mode=cut_mode,
                cursor_ms=cursor,
                silence_regions=remaining_regions,
            )

            if cut is None:
                logger.info(
                    "No %s-mode cut found near %.1f s; leaving the tail unsplit.",
                    cut_mode,
                    ideal_cut / 1000.0,
                )
                break

            if cut <= cursor:
                logger.warning(
                    "Discarded non-forward cut at %.1f s; leaving the tail unsplit.",
                    cut / 1000.0,
                )
                break

            cut_points.append(cut)
            cut_methods.append(method)
            cursor = cut

            # Don't create a tiny leftover tail
            if audio_length - cursor < target_length_ms * 0.25:
                break

        logger.info(
            "Computed %d cut points: %s",
            len(cut_points),
            ", ".join(f"{cp / 1000.0:.1f}s({m})" for cp, m in zip(cut_points, cut_methods, strict=False)),
        )

    # ── Step 3: slice ─────────────────────────────────────────────────
    boundaries = [0] + cut_points + [audio_length]
    output_chunks = []
    edge_trim_threshold_db = _edge_trim_threshold_db(silence_thresh, cut_mode)
    max_edge_silence_ms = None if keep_silence is True else max(0, int(keep_silence))

    for i in range(len(boundaries) - 1):
        chunk = audio[boundaries[i] : boundaries[i + 1]]
        if max_edge_silence_ms is not None and len(chunk) > 0:
            chunk = _limit_edge_silence(
                chunk,
                max_edge_silence_ms,
                edge_trim_threshold_db,
                trim_leading=i > 0,
                trim_trailing=i < len(boundaries) - 2,
            )
        if len(chunk) > 0:
            output_chunks.append(chunk)

    if not output_chunks:
        logger.info("No chunks produced; exporting full audio as single chunk.")
        output_chunks = [audio]

    durations = [len(c) / 1000.0 for c in output_chunks]
    logger.info(
        "Chunk durations (s): %s",
        ", ".join(f"{d:.1f}" for d in durations),
    )

    # ── Step 4: export ────────────────────────────────────────────────
    target_dir = resolve_output_folder(input_file, output_dir)
    logger.info("Creating folder %s...", target_dir)
    os.makedirs(target_dir, exist_ok=True)
    clear_previous_chunks(target_dir)

    logger.info(f"Exporting {len(output_chunks)} files...")

    input_ext = os.path.splitext(input_file)[1].lower().strip(".")
    if not input_ext:
        input_ext = "wav"

    for i, chunk in enumerate(output_chunks):
        out_file = os.path.join(target_dir, f"chunk_{i:04d}.{input_ext}")
        try:
            chunk.export(out_file, format=input_ext)
        except Exception as e:
            logger.exception(f"Error exporting chunk {i}: {e}")
            return -1

    logger.info("Done! Dataset organized and formatted.")
    return len(output_chunks)


# Запуск
if __name__ == "__main__":
    import sys

    INPUT_AUDIO = sys.argv[1] if len(sys.argv) > 1 else "source.wav"
    OUTPUT_FOLDER = sys.argv[2] if len(sys.argv) > 2 else "ready_files"

    prepare_rvc_dataset(INPUT_AUDIO, OUTPUT_FOLDER)
