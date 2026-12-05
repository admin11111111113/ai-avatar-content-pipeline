# Стоковое видео по запросу через внешний сток-движок (Pexels → фото; ключи движок берёт из своих настроек, путь — paths.stock_engine_dir)
import os, shutil, subprocess, sys

_api = None


def _lite():
    global _api
    if _api is None:
        from config import path as cfg_path
        sys.path.insert(0, cfg_path('stock_engine_dir'))
        cwd = os.getcwd()
        from generate import lite
        _, _api = lite()
        _api._reel_used_clips = set()
        os.chdir(cwd)
    return _api


def broll(query, dur, out):
    """Клип 1080x1920 длиной dur секунд по английскому запросу query (видео; если нет — фото с Ken Burns)."""
    api = _lite()
    cwd = os.getcwd()
    src, is_video = api._pexels_download(query, 'ar_' + os.path.splitext(os.path.basename(out))[0])
    os.chdir(cwd)
    if not src:
        raise RuntimeError(f'сток не нашёл: {query}')
    fill = 'scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920'
    if is_video:
        cmd = ['ffmpeg', '-y', '-v', 'error', '-stream_loop', '-1', '-i', src, '-t', f'{dur:.2f}',
               '-vf', f'{fill},fps=30,zoompan=z=\'1+0.06*on/{int(dur * 30)}\':d=1:s=1080x1920:fps=30', '-an']
    else:
        cmd = ['ffmpeg', '-y', '-v', 'error', '-loop', '1', '-i', src, '-t', f'{dur:.2f}',
               '-vf', f'{fill},zoompan=z=\'1+0.12*on/{int(dur * 30)}\':d=1:s=1080x1920:fps=30']
    subprocess.run(cmd + ['-c:v', 'libx264', '-preset', 'veryfast', '-crf', '19', '-pix_fmt', 'yuv420p', out], check=True)
    return out
