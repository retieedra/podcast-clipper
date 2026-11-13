"""Transcribe local audio with an on-device Whisper model."""
import json,sys,os
from pathlib import Path
os.environ["PATH"]=str(Path(sys.executable).parent)+os.pathsep+os.environ.get("PATH","")
os.environ["HF_HOME"]=str(Path(__file__).resolve().parent/".data/models")
from contextlib import redirect_stdout
import mlx_whisper
import wave
import numpy as np
with wave.open(sys.argv[1], 'rb') as audio_file:
    if audio_file.getframerate()!=16000 or audio_file.getnchannels()!=1 or audio_file.getsampwidth()!=2:
        raise ValueError('Transcription expects 16 kHz mono PCM audio.')
    audio=np.frombuffer(audio_file.readframes(audio_file.getnframes()),dtype=np.int16).astype(np.float32)/32768.0
with redirect_stdout(sys.stderr):
    result=mlx_whisper.transcribe(audio,path_or_hf_repo='mlx-community/whisper-base-mlx',verbose=False)
print(json.dumps([{'start':s['start'],'end':s['end'],'text':s['text']} for s in result['segments']]))
