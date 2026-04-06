import os
from pydub import AudioSegment

def smart_join(input_dir, output_dir, output_filename="final_audio.wav", add_markers=True):
    if not input_dir or not os.path.exists(input_dir):
        print(f"❌ Error: Input directory not found: {input_dir}")
        return -1
    
    if not output_dir.strip():
        print(f"❌ Error: Output directory cannot be empty")
        return -1
    
    files = sorted([f for f in os.listdir(input_dir) if f.lower().endswith(('.wav', '.mp3', '.m4a', '.flac', '.ogg'))])
    if not files:
        print(f"❌ Error: No audio files found in {input_dir}")
        return -1
    
    print(f"🔍 Found {len(files)} files. Joining...")
    
    combined = AudioSegment.empty()
    for i, filename in enumerate(files):
        try:
            chunk = AudioSegment.from_file(os.path.join(input_dir, filename))
            combined += chunk
            print(f"  {i+1}/{len(files)}: {filename} added")
        except Exception as e:
            print(f"  ⚠️ Skipping {filename}: {e}")
    
    os.makedirs(output_dir, exist_ok=True)
    output_path = os.path.join(output_dir, output_filename)
    
    format_ext = output_filename.split('.')[-1] if '.' in output_filename else 'wav'
    combined.export(output_path, format=format_ext)
    
    print(f"✅ Successfully joined {len(files)} chunks into {output_path}")
    return 0
