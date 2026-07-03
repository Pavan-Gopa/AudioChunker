import os
import struct

from pydub import AudioSegment

from logger_config import get_logger

logger = get_logger(__name__)

WAV_MARKER_FORMATS = {"wav", "wave"}
RESOLVE_EDL_FPS_OPTIONS = (24, 25, 30)


def build_output_folder_name(input_dir):
    folder_name = os.path.basename(os.path.normpath(input_dir))
    return folder_name.strip() or "joined_audio"


def resolve_output_folder(input_dir, output_dir):
    return os.path.join(output_dir, build_output_folder_name(input_dir))


def _resolve_marker_edl_paths(output_path):
    base, _ = os.path.splitext(output_path)
    return [f"{base}.resolve_markers_{fps}fps.edl" for fps in RESOLVE_EDL_FPS_OPTIONS]


def _clear_previous_marker_edls(output_path):
    for edl_path in _resolve_marker_edl_paths(output_path):
        if os.path.exists(edl_path):
            try:
                os.remove(edl_path)
            except OSError as exc:
                logger.warning("Failed to remove stale Resolve marker EDL %s: %s", edl_path, exc)


def _build_wav_marker_chunks(markers):
    cue_entries = []
    label_subchunks = []

    for marker_id, marker in enumerate(markers, start=1):
        sample_offset = int(marker["sample_offset"])
        label_text = marker["label"].encode("utf-8", errors="replace") + b"\x00"

        cue_entries.append(
            struct.pack(
                "<II4sIII",
                marker_id,
                sample_offset,
                b"data",
                0,
                0,
                sample_offset,
            )
        )

        label_data = struct.pack("<I", marker_id) + label_text
        label_chunk = b"labl" + struct.pack("<I", len(label_data)) + label_data
        if len(label_data) % 2:
            label_chunk += b"\x00"
        label_subchunks.append(label_chunk)

    cue_data = struct.pack("<I", len(markers)) + b"".join(cue_entries)
    cue_chunk = b"cue " + struct.pack("<I", len(cue_data)) + cue_data

    list_data = b"adtl" + b"".join(label_subchunks)
    list_chunk = b"LIST" + struct.pack("<I", len(list_data)) + list_data
    if len(list_data) % 2:
        list_chunk += b"\x00"

    return cue_chunk, list_chunk


def _marker_to_sample_offsets(markers, sample_rate):
    output = []
    for marker in markers:
        output.append(
            {
                "label": marker["label"],
                "sample_offset": int(round(marker["time_ms"] * sample_rate / 1000.0)),
            }
        )
    return output


def _write_wav_markers(path, markers, sample_rate):
    if not markers:
        return

    with open(path, "rb") as f:
        wav_bytes = f.read()

    if wav_bytes[:4] != b"RIFF" or wav_bytes[8:12] != b"WAVE":
        raise ValueError(f"Markers are only supported for RIFF/WAVE files: {path}")

    chunks = []
    offset = 12
    while offset + 8 <= len(wav_bytes):
        chunk_id = wav_bytes[offset : offset + 4]
        chunk_size = struct.unpack("<I", wav_bytes[offset + 4 : offset + 8])[0]
        chunk_end = offset + 8 + chunk_size
        padded_end = chunk_end + (chunk_size % 2)
        chunk_bytes = wav_bytes[offset:padded_end]

        # Replace any previous cue/label metadata so repeated joins stay deterministic.
        if chunk_id == b"cue ":
            offset = padded_end
            continue
        if chunk_id == b"LIST" and wav_bytes[offset + 8 : offset + 12] == b"adtl":
            offset = padded_end
            continue

        chunks.append(chunk_bytes)
        offset = padded_end

    cue_chunk, list_chunk = _build_wav_marker_chunks(_marker_to_sample_offsets(markers, sample_rate))
    body = b"".join(chunks) + cue_chunk + list_chunk
    riff_size = 4 + len(body)

    with open(path, "wb") as f:
        f.write(b"RIFF")
        f.write(struct.pack("<I", riff_size))
        f.write(b"WAVE")
        f.write(body)


def _frames_to_timecode(total_frames, fps, start_hour=1):
    frames_per_hour = fps * 60 * 60
    frames_per_minute = fps * 60

    total = int(total_frames) + (start_hour * frames_per_hour)
    hours = total // frames_per_hour
    total %= frames_per_hour
    minutes = total // frames_per_minute
    total %= frames_per_minute
    seconds = total // fps
    frames = total % fps
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}:{frames:02d}"


def _sanitize_edl_note(text):
    safe = str(text).replace("\r", " ").replace("\n", " ").strip()
    if not safe:
        return "Segment"
    return safe.encode("ascii", errors="replace").decode("ascii")


def _write_resolve_marker_edl(output_path, markers, fps):
    if not markers:
        return None

    base, _ = os.path.splitext(output_path)
    edl_path = f"{base}.resolve_markers_{fps}fps.edl"
    lines = ["TITLE: AudioChunker Markers", ""]

    for index, marker in enumerate(markers, start=1):
        start_frame = int(round(marker["time_ms"] * fps / 1000.0))
        end_frame = start_frame + 1
        start_tc = _frames_to_timecode(start_frame, fps)
        end_tc = _frames_to_timecode(end_frame, fps)
        note = _sanitize_edl_note(marker["label"])
        lines.append(f"{index:03d}  001      V     C        {start_tc} {end_tc} {start_tc} {end_tc}")
        lines.append("")
        lines.append(note)
        lines.append("")

    with open(edl_path, "w", encoding="ascii", errors="replace") as f:
        f.write("\n".join(lines).rstrip() + "\n")

    return edl_path


def smart_join(input_dir, output_dir, output_filename="final_audio.wav", add_markers=True):
    if not input_dir or not os.path.exists(input_dir):
        logger.error(f"Input directory not found: {input_dir}")
        return -1

    if not output_dir.strip():
        logger.error("Output directory cannot be empty")
        return -1

    files = sorted([f for f in os.listdir(input_dir) if f.lower().endswith((".wav", ".mp3", ".m4a", ".flac", ".ogg"))])
    if not files:
        logger.error(f"No audio files found in {input_dir}")
        return -1

    logger.info(f"Found {len(files)} files. Joining...")

    combined = AudioSegment.empty()
    marker_positions = []
    elapsed_ms = 0
    loaded_count = 0
    for i, filename in enumerate(files):
        try:
            chunk = AudioSegment.from_file(os.path.join(input_dir, filename))
            marker_positions.append(
                {
                    "label": os.path.splitext(filename)[0],
                    "time_ms": elapsed_ms,
                }
            )
            combined += chunk
            elapsed_ms += len(chunk)
            loaded_count += 1
            logger.debug(f"  {i + 1}/{len(files)}: {filename} added")
        except Exception as e:
            logger.warning(f"Skipping {filename}: {e}")

    if loaded_count == 0:
        logger.error("No readable audio chunks were loaded.")
        return -1

    final_output_dir = resolve_output_folder(input_dir, output_dir)
    os.makedirs(final_output_dir, exist_ok=True)
    output_path = os.path.join(final_output_dir, output_filename)
    _clear_previous_marker_edls(output_path)

    format_ext = output_filename.split(".")[-1] if "." in output_filename else "wav"
    combined.export(output_path, format=format_ext)

    if add_markers:
        if format_ext.lower() in WAV_MARKER_FORMATS:
            try:
                _write_wav_markers(output_path, marker_positions, combined.frame_rate)
                logger.info("Embedded %s segment markers into %s", len(marker_positions), output_path)
            except Exception as e:
                logger.warning("Failed to embed segment markers into %s: %s", output_path, e)
        else:
            logger.warning(
                "Segment markers are currently embedded only for WAV output. "
                "Use a .wav filename to view markers in editors."
            )

        generated_edls = []
        for fps in RESOLVE_EDL_FPS_OPTIONS:
            try:
                edl_path = _write_resolve_marker_edl(output_path, marker_positions, fps)
                if edl_path:
                    generated_edls.append(edl_path)
            except Exception as e:
                logger.warning("Failed to write Resolve marker EDL at %sfps: %s", fps, e)

        if generated_edls:
            logger.info(
                "Generated Resolve marker EDL sidecars: %s",
                ", ".join(os.path.basename(path) for path in generated_edls),
            )

    logger.info(f"Successfully joined {loaded_count} chunks into {output_path}")
    return 0
