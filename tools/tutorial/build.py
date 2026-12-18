"""錄好的畫面 + 旁白 → <A|B>.mp4（1920x1080、30fps、H.264 + AAC）與字幕 <A|B>.zh-TW.vtt、章節 <A|B>.chapters.vtt。
等待的片段（skipWhile 標記，例如截圖辨識、產生正式 PDF）會剪掉。用法：python3 build.py A（在工作目錄執行）。
"""
import json, os, subprocess, sys

key = sys.argv[1]; d = f'rec_{key}'
tl = json.load(open(f'{d}/timeline.json')); N = json.load(open('durations.json'))
skips = [(a, b) for a, b in tl['skips'] if b - a > 1]
def m(t): return t - sum(b - a for a, b in skips if b <= t) - sum(t - a for a, b in skips if a < t < b)
fr = tl['frames']
with open(f'{d}/list.txt', 'w') as f:
    for i, (t, name) in enumerate(fr):
        start = 0 if i == 0 else t
        nxt = fr[i + 1][0] if i + 1 < len(fr) else tl['end']
        f.write(f"file '{name}'\nduration {max(0.001, nxt - start):.4f}\n")
    f.write(f"file '{fr[-1][1]}'\n")
sel = '+'.join(f'between(t,{a:.3f},{b:.3f})' for a, b in skips) or '0'
total = m(tl['end'])
subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', f'{d}/list.txt',
    '-vf', f"fps=30,select='not({sel})',setpts=N/30/TB,scale=1920:1080:flags=lanczos,format=yuv420p",
    '-c:v', 'libx264', '-preset', 'slow', '-crf', '20', '-tune', 'stillimage', '-an', f'{d}/video.mp4'], check=True)
ins, flt = [], []
for i, (t, cid) in enumerate(tl['caps']):
    ins += ['-i', f'audio/{cid}.wav']; ms = int(m(t) * 1000) + 150
    flt.append(f'[{i+1}:a]aresample=48000,adelay={ms}|{ms}[a{i}]')
n = len(tl['caps'])
fc = ';'.join(flt) + ';' + ''.join(f'[a{i}]' for i in range(n)) + f'amix=inputs={n}:normalize=0,apad,atrim=0:{total:.2f},volume=1.6[aout]'
out = f'{key}.mp4'
subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', f'{d}/video.mp4', *ins, '-filter_complex', fc, '-map', '0:v', '-map', '[aout]',
    '-c:v', 'copy', '-c:a', 'aac', '-b:a', '160k', '-movflags', '+faststart', '-shortest', out], check=True)
def ts(x): h = int(x // 3600); mi = int(x % 3600 // 60); s = x % 60; return f'{h:02d}:{mi:02d}:{s:06.3f}'
caps = [(m(t), cid) for t, cid in tl['caps']]
with open(f'{key}.zh-TW.vtt', 'w') as f:
    f.write('WEBVTT\n\n')
    for i, (s, cid) in enumerate(caps):
        e = min(s + N[cid]['dur'] + 0.5, caps[i + 1][0] if i + 1 < len(caps) else total)
        f.write(f'{i+1}\n{ts(s + 0.15)} --> {ts(e)}\n{N[cid]["sub"]}\n\n')
ch = [(m(t), title) for t, title in tl['chapters']]
with open(f'{key}.chapters.vtt', 'w') as f:
    f.write('WEBVTT\n\n')
    for i, (s, title) in enumerate(ch):
        e = ch[i + 1][0] if i + 1 < len(ch) else total
        f.write(f'{ts(s)} --> {ts(e)}\n{title}\n\n')
print(key, f'{total:.1f}s', [(f'{int(s//60)}:{int(s%60):02d}', x) for s, x in ch])
