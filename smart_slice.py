import os
from pydub import AudioSegment
from pydub.silence import split_on_silence

def prepare_rvc_dataset(input_file, output_dir, keep_silence=True, target_length_ms=120000, silence_thresh=-16):
    if not input_file or not os.path.exists(input_file):
        print(f"❌ Error: Input file not found: {input_file}")
        return

    supported_formats = ('.wav', '.mp3', '.m4a', '.flac', '.ogg', '.mp4')
    if not input_file.lower().endswith(supported_formats):
        print(f"❌ Error: Unsupported audio format. Use: {', '.join(supported_formats)}")
        return
    
    if not output_dir.strip():
        print(f"❌ Error: Output directory cannot be empty")
        return}")
        return
    
    if not output_dir.strip():
        print(f"❌ Error: Output directory cannot be empty")
        return
        audio = AudioSegment.from_file(input_file)
    except Exception as e:
        print(f"❌ Error loading audio: {e}")
        return

    print("🔍 Analyzing silence and smart slicing...")
    # Silence detection settings
    chunks = split_on_silence(
        audio,
        min_silence_len=400,            
        silence_thresh=silence_thresh, 
        keep_silence=keep_silence               
    )

    print(f"✂️ Found {len(chunks)} raw fragments. Stitching short chunks...")
    
    # Target chunk length comes from user settings
    target_length = target_length_ms 
    output_chunks = []
    
    if chunks:
        current_chunk = chunks[0]
        for chunk in chunks[1:]:
            if len(current_chunk) < target_length:
                current_chunk += chunk
            else:
                output_chunks.append(current_chunk)
                current_chunk = chunk
        output_chunks.append(current_chunk) # Add final tail

    print(f"📁 Creating folder {output_dir}...")
    os.makedirs(output_dir, exist_ok=True)

    print(f"💾 Exporting {len(output_chunks)} files...")
    
    # Detect original audio format
    input_ext = os.path.splitext(input_file)[1].lower().strip('.')
    if not input_ext:
        input_ext = "wav"

    for i, chunk in enumerate(output_chunks):
        out_file = os.path.join(output_dir, f"chunk_{i:04d}.{input_ext}")
        # Export with the same format completely identically
        chunk.export(out_file, format=input_ext)

    print("✅ Done! Dataset organized and formatted.")

# Запуск
if __name__ == "__main__":
    import sys
    # Укажите путь к вашей идеальной записи лектора
    INPUT_AUDIO = sys.argv[1] if len(sys.argv) > 1 else "source.wav" 
    # Укажите, куда сохранить готовые чанки
    OUTPUT_FOLDER = sys.argv[2] if len(sys.argv) > 2 else "ready_files/chunks"       
    
    prepare_rvc_dataset(INPUT_AUDIO, OUTPUT_FOLDER)
