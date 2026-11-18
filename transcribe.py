"""Transcribe local audio with an on-device Whisper model."""
import json,sys,os
from pathlib import Path
os.environ["PATH"]=str(Path(sys.executable).parent)+os.pathsep+os.environ.get("PATH","")
os.environ["HF_HOME"]=str(Path(__file__).resolve().parent/".data/models")
from contextlib import redirect_stdout
import mlx_whisper
import local_config
import wave
import numpy as np
with wave.open(sys.argv[1], 'rb') as audio_file:
    if audio_file.getframerate()!=16000 or audio_file.getnchannels()!=1 or audio_file.getsampwidth()!=2:
        raise ValueError('Transcription expects 16 kHz mono PCM audio.')
    audio=np.frombuffer(audio_file.readframes(audio_file.getnframes()),dtype=np.int16).astype(np.float32)/32768.0
with redirect_stdout(sys.stderr):
    result=mlx_whisper.transcribe(audio,path_or_hf_repo=local_config.settings().get('WHISPER_MODEL') or 'mlx-community/whisper-base-mlx',verbose=False,word_timestamps=True)
words=[{'start':w['start'],'end':w['end'],'text':w['word'].strip()} for s in result['segments'] for w in s.get('words',[]) if w['word'].strip() and w['end']>w['start']]
if not words:raise RuntimeError('Whisper could not align the spoken words. Try a clearer recording.')
print(json.dumps(words))
