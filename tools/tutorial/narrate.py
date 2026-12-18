"""旁白：narration.json 的每一句 → audio/<代號>.wav 與 durations.json（秒數、字幕文字、語音辨識轉回的文字）。

離線語音合成（sherpa-onnx + Kokoro multi-lang v1.1，第 3 號聲音）；英文縮寫改成念得出來的寫法（字幕不變）。
語音辨識轉回的文字（asr）用來檢查念得對不對：聽不到聲音也能比對。在工作目錄（不是 repo）執行，見 README.md。
"""
import json, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ttslib import asr, synth  # noqa: E402

VOICE, SPEED = 3, 1.05
SPOKEN = [(r'Ctrl\+V', 'control 加 v'), (r'\bAD\b', 'a d'), (r'\bPDF\b', 'p d f'), (r'SharePoint', 'share point'),
          (r'日報 Mail', '日報郵件'), (r'\bNote\b', '備註欄'), (r'\bNormal\b', 'normal'), (r'\bWarning\b', 'warning'), (r'\bFailed\b', 'failed'),
          (r'[「」]', '')]
def spoken(s):
    for a, b in SPOKEN: s = re.sub(a, b, s)
    return s
d = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'narration.json'), encoding='utf-8')); out = {}
os.makedirs('audio', exist_ok=True)
for v in d.values():
    for k, s in v['lines'].items():
        dur = synth(spoken(s), f'audio/{k}.wav', VOICE, SPEED)
        out[k] = {'sub': s, 'dur': round(dur, 2), 'asr': asr(f'audio/{k}.wav')}
        print(k, out[k]['dur'], out[k]['asr'], flush=True)
json.dump(out, open('durations.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
