"""離線語音合成與辨識（sherpa-onnx）。模型放在 TUTORIAL_MODELS（預設 ./models）：
- kokoro-multi-lang-v1_1/（語音合成）
- sherpa-onnx-paraformer-zh-small-2024-03-09/（語音辨識，只用來檢查旁白念得對不對）
下載方式見 README.md。"""
import os

import numpy as np
import sherpa_onnx
import soundfile as sf

MODELS = os.path.abspath(os.environ.get('TUTORIAL_MODELS', 'models'))
M = os.path.join(MODELS, 'kokoro-multi-lang-v1_1')
_tts = None
def tts():
    global _tts
    if _tts is None:
        cfg = sherpa_onnx.OfflineTtsConfig(model=sherpa_onnx.OfflineTtsModelConfig(
            kokoro=sherpa_onnx.OfflineTtsKokoroModelConfig(model=f'{M}/model.onnx', voices=f'{M}/voices.bin', tokens=f'{M}/tokens.txt',
                data_dir=f'{M}/espeak-ng-data', dict_dir=f'{M}/dict', lexicon=f'{M}/lexicon-us-en.txt,{M}/lexicon-zh.txt'),
            num_threads=4), rule_fsts=f'{M}/date-zh.fst,{M}/phone-zh.fst,{M}/number-zh.fst', max_num_sentences=1)
        _tts = sherpa_onnx.OfflineTts(cfg)
    return _tts
def synth(text, path, sid, speed=1.0):
    a = tts().generate(text, sid=sid, speed=speed)
    s = np.array(a.samples, dtype=np.float32)
    sf.write(path, s, a.sample_rate); return len(s) / a.sample_rate
_asr = None
def asr(path):
    global _asr
    if _asr is None:
        d = os.path.join(MODELS, 'sherpa-onnx-paraformer-zh-small-2024-03-09')
        _asr = sherpa_onnx.OfflineRecognizer.from_paraformer(paraformer=f'{d}/model.int8.onnx', tokens=f'{d}/tokens.txt', num_threads=4)
    s, sr = sf.read(path, dtype='float32')
    st = _asr.create_stream(); st.accept_waveform(sr, s); _asr.decode_stream(st); return st.result.text
