from pathlib import Path
import math, wave, array
BASE=Path(__file__).resolve().parent / "static" / "audio"
BASE.mkdir(parents=True,exist_ok=True)
for name,notes in {"gentle":[523.25,659.25,783.99],"chime":[587.33,880,659.25],
                   "bright":[659.25,783.99,1046.50]}.items():
    data=array.array("h")
    rate=22050
    for hz in notes:
        for i in range(int(rate*.45)):
            t=i/rate
            envelope=min(t/.035,1)*max(0,1-t/.45)**1.7
            sample=(math.sin(2*math.pi*hz*t)+.25*math.sin(4*math.pi*hz*t))*envelope
            data.append(int(sample*11000))
        data.extend([0]*int(rate*.12))
    with wave.open(str(BASE/(name+".wav")),"wb") as sound:
        sound.setnchannels(1);sound.setsampwidth(2);sound.setframerate(rate);sound.writeframes(data.tobytes())
