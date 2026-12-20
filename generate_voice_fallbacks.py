"""Development-only script for the bundled offline voice fallback WAVs.
Requires Linux Flite 2.2 and its US English RMS/SLT voice libraries.
The Roman Urdu phrase is synthesized phonetically, not natural Urdu TTS.
Windows users do not need Flite: the generated WAV files are included.
"""
from pathlib import Path
import ctypes
import wave
import array
import numpy as np
from scipy.signal import resample_poly
from math import gcd

folder = Path(__file__).resolve().parent / "static" / "audio"
flite = ctypes.CDLL("libflite.so.1", mode=ctypes.RTLD_GLOBAL)
flite.flite_init()
flite.flite_text_to_speech.argtypes = [ctypes.c_char_p, ctypes.c_void_p, ctypes.c_char_p]
flite.flite_text_to_speech.restype = ctypes.c_float
for gender, model in [("female", "slt"), ("male", "rms")]:
    lib = ctypes.CDLL(f"libflite_cmu_us_{model}.so.1",mode=ctypes.RTLD_GLOBAL)
    register = getattr(lib,f"register_cmu_us_{model}")
    register.argtypes = [ctypes.c_char_p]
    register.restype = ctypes.c_void_p
    voice = register(None)
    output = folder / f"voice_{gender}.wav"
    seconds=flite.flite_text_to_speech(b"Aap kee medicine ka time ho gya hai.",voice,str(output).encode())
    print(gender, seconds)
    with wave.open(str(output),"rb") as wav:
        source_rate=wav.getframerate()
        data=np.frombuffer(wav.readframes(wav.getnframes()),dtype="<i2").astype(float)
    rate=22050
    g=gcd(rate,source_rate)
    resampled=resample_poly(data,rate//g,source_rate//g)
    normal=resampled/(max(abs(resampled)) or 1)*20000
    for ring in ["gentle","chime","bright"]:
        with wave.open(str(folder/f"{ring}.wav"),"rb") as wav:
            tone=np.frombuffer(wav.readframes(wav.getnframes()),dtype="<i2")
        combined=np.concatenate([tone,np.zeros(int(rate*.2)),normal]).clip(-32768,32767).astype("<i2")
        with wave.open(str(folder/f"{ring}_{gender}.wav"),"wb") as wav:
            wav.setnchannels(1);wav.setframerate(rate);wav.setsampwidth(2);wav.writeframes(combined.tobytes())
