# Версия ролика только для Instagram: поверх — плашка «НАПИШИ „ХОЧУ“» (кодовое слово ChatPlace → подарок в директ → ТГ).
# В общем ролике призыв «ссылка в шапке» (он же идёт на YouTube/TikTok/VK), а подпись Instagram под Reels почти не читают —
# поэтому кодовое слово показываем в кадре: в середине (до конца досматривают немногие) и в последние секунды.
import os, subprocess
import fx

PHRASE, SITE = 'НАПИШИ «ХОЧУ»', 'в комментарии — пришлю 10 промптов'   # без эмодзи: в шрифте плашки их нет (квадратик)
Y = 560                                          # под плашкой «ПОДПИШИСЬ / мой ТГ» (она вверху, до ~380)
SHOW = 4.5                                       # секунд на один показ


def make(video):
    out = video[:-4] + '_ig.mp4'
    if os.path.exists(out) and os.path.getmtime(out) >= os.path.getmtime(video):
        return out
    dur = float(subprocess.check_output(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', video], text=True))
    mov = out[:-4] + '_badge.mov'
    fx.badge('sticker', PHRASE, SITE, SHOW, mov)
    t1, t2 = round(dur * 0.4, 2), round(max(dur * 0.4 + SHOW + 1, dur - SHOW - 0.3), 2)
    flt = (f'[1:v]setpts=PTS-STARTPTS+{t1}/TB[a];[2:v]setpts=PTS-STARTPTS+{t2}/TB[b];'
           f'[0:v][a]overlay=0:{Y}:eof_action=pass[v1];[v1][b]overlay=0:{Y}:eof_action=pass[v]')
    subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', video, '-i', mov, '-i', mov, '-filter_complex', flt, '-map', '[v]', '-map', '0:a?',
                    '-c:v', 'libx264', '-crf', '20', '-preset', 'medium', '-c:a', 'copy', '-movflags', '+faststart', out],
                   check=True, capture_output=True, creationflags=0x08000000)
    os.remove(mov)
    return out


if __name__ == '__main__':                       # проба: python ig_cta.py out/n18.mp4
    import sys
    print(make(os.path.abspath(sys.argv[1])))
