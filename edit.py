# Монтаж ролика с аватаром: субтитры (ключевые слова жёлтым), punch-in зумы, полноэкранные карточки, щелчки на склейках.
#   python edit.py plan.json
# plan.json: {"video": "in/x.mp4", "out": "out/x.mp4", "fix": {"слово": "Замена"}, "keywords": ["стем", ...],
#             "inserts": [{"at": "фраза", "until": "фраза", "kind": "num|title|chat", "args": {...}, "sfx": "success"}],
#             "sounds": [{"at": "фраза", "cat": "laugh", "vol": 0.5}],
#             "react": {..., "layout": "split|pip", "intro": "full", "pip_d": 300, "pip_y": 1520, "bob": 14}, "exp": {"tone": ..., "look": ..., ...}}
import glob, json, os, random, re, subprocess, sys
import cards
from config import TG_LINK, path as cfg_path

HERE = os.path.dirname(os.path.abspath(__file__))
SFX = cfg_path('sfx_default')                   # звук по умолчанию (whoosh)
SFX_GAIN = 0.5                                  # пользователь 2026-11-02: «спецэффекты потише» — общий множитель громкости звуков
SOUNDS = cfg_path('sfx_library')                # категории: whoosh, reels_transition, reels_hook, impact, laugh, success, money, notification, counter...


SFX_HIST = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'sfx_history.json')   # файлы звуков прошлых роликов
_used = []                                       # звуки текущего ролика


def _hist():
    try: return json.load(open(SFX_HIST, encoding='utf-8'))
    except (OSError, ValueError): return []


def sound(cat, seed):
    """Звук по категории (папка библиотеки Лайт) или путь к файлу; выбор стабилен для одного ролика.
    Пользователь: «звуки одни и те же» — сначала берём файлы, которых не было ни в этом, ни в последних роликах"""
    if cat == 'counter': cat = 'reels_transition'   # «тыдыдыд» барабанной дроби — надоел, не используем
    if not cat: return SFX
    if os.path.isfile(cat): return cat
    fs = sorted(glob.glob(os.path.join(SOUNDS, cat, '*.mp3')))
    random.Random(seed).shuffle(fs)
    old = set(_hist()[-40:])
    fs.sort(key=lambda p: (p in _used, p in old))   # стабильная сортировка: свежие вперёд, порядок внутри — по seed
    for p in fs:                                 # в библиотеке есть битые mp3 — берём первый, который реально читается
        if subprocess.run(['ffmpeg', '-v', 'error', '-i', p, '-f', 'null', '-'], capture_output=True).returncode == 0:
            _used.append(p)
            return p
    return SFX


def norm(w):
    return re.sub(r'[^\wё-]', '', w.lower()).replace('ё', 'е')


def groq_words(video, lang='ru'):
    """Тайминги слов через Groq whisper-large-v3 (не ест память ПК). Слова без пунктуации."""
    import uuid, urllib.request
    from pilot_common import groq_keys
    mp3 = video + '.mp3'
    subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', video, '-vn', '-ac', '1', '-b:a', '64k', mp3], check=True)
    b = uuid.uuid4().hex
    fields = [('model', 'whisper-large-v3'), ('language', lang), ('response_format', 'verbose_json'), ('timestamp_granularities[]', 'word')]
    body = b''.join(f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k, v in fields)
    body += (f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="a.mp3"\r\nContent-Type: audio/mpeg\r\n\r\n'.encode()
             + open(mp3, 'rb').read() + f'\r\n--{b}--\r\n'.encode())
    err = None
    for k in groq_keys():
        try:
            r = urllib.request.Request('https://api.groq.com/openai/v1/audio/transcriptions', body,
                                       {'Authorization': 'Bearer ' + k, 'Content-Type': f'multipart/form-data; boundary={b}', 'User-Agent': 'Mozilla/5.0'})
            d = json.load(urllib.request.urlopen(r, timeout=300))
            return [{'w': w['word'].strip(), 's': w['start'], 'e': w['end']} for w in d['words'] if w['word'].strip()]
        except Exception as e:
            err = e
    raise RuntimeError(f'Groq whisper: {err}')


def align(script, heard):
    """Текст сценария (с пунктуацией и правильным написанием) + тайминги распознанных слов"""
    import difflib
    toks = script.split()
    a, b = [norm(t) for t in toks], [norm(w['w']) for w in heard]
    tm = [None] * len(toks)
    for blk in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks():
        for k in range(blk.size):
            tm[blk.a + k] = (heard[blk.b + k]['s'], heard[blk.b + k]['e'])
    known = [i for i, t in enumerate(tm) if t]
    if len(known) < len(toks) * 0.6:
        return None                              # совпало мало — сценарий и озвучка разошлись, берём распознанное как есть
    for i in range(len(toks)):                   # несовпавшие слова — равномерно между соседями
        if tm[i]: continue
        lo = max((j for j in known if j < i), default=None); hi = min((j for j in known if j > i), default=None)
        s0 = tm[lo][1] if lo is not None else 0.0
        s1 = tm[hi][0] if hi is not None else s0 + 0.4 * (i - (lo or 0))
        gap = [j for j in range(i, len(toks)) if not tm[j] and (hi is None or j < hi)]
        n = len(gap) + 1
        for q, j in enumerate(gap):
            tm[j] = (s0 + (s1 - s0) * (q + 0.1) / n, s0 + (s1 - s0) * (q + 1) / n)
    return [{'w': t, 's': s, 'e': e} for t, (s, e) in zip(toks, tm)]


def words_of(video, fix, script=None, lang='ru'):
    cache = video + '.words.json'                # распознавание дорогое — кэшируем по размеру файла
    key = os.path.getsize(video)
    if os.path.exists(cache) and json.load(open(cache, encoding='utf-8'))['key'] == key:
        ws = json.load(open(cache, encoding='utf-8'))['ws']
    else:
        ws = None
        if script:                               # есть текст сценария: Groq даёт тайминги, текст берём из сценария
            try:
                ws = align(script, groq_words(video, lang))
            except Exception as e:
                print('Groq whisper не сработал, распознаю на ПК:', e)
        if not ws:
            from faster_whisper import WhisperModel
            m = WhisperModel('medium', device='cpu', compute_type='int8', cpu_threads=4)
            segs, _ = m.transcribe(video, language=lang, word_timestamps=True)
            ws = [{'w': w.word.strip(), 's': w.start, 'e': w.end} for s in segs for w in s.words if w.word.strip()]
        json.dump({'key': key, 'ws': ws}, open(cache, 'w', encoding='utf-8'), ensure_ascii=False)
    for i in range(len(ws) - 1, 0, -1):          # «телеграм -канале» → «телеграм-канале»
        if ws[i]['w'].startswith('-') and len(ws[i]['w']) > 1:
            ws[i - 1] = {'w': ws[i - 1]['w'] + ws[i]['w'], 's': ws[i - 1]['s'], 'e': ws[i]['e']}; del ws[i]
    text = ' '.join(w['w'] for w in ws)
    for a, b in fix.items():                     # склейки вида «Чат джи-пи-ти» → «ChatGPT»: правим по словам
        aw = a.split()
        i = 0
        while i <= len(ws) - len(aw):
            if [norm(x['w']) for x in ws[i:i + len(aw)]] == [norm(x) for x in aw]:
                tail = re.sub(r'^[\w\-ёЁ]+', '', ws[i + len(aw) - 1]['w'])
                ws[i:i + len(aw)] = [{'w': b + tail, 's': ws[i]['s'], 'e': ws[i + len(aw) - 1]['e']}]
            i += 1
    return ws, text


def find(ws, phrase, start=0):
    pw = [norm(x) for x in phrase.split()]
    for i in range(start, len(ws) - len(pw) + 1):
        if [norm(x['w']) for x in ws[i:i + len(pw)]] == pw:
            return i
    raise ValueError(f'фраза не найдена: {phrase}')


def ts(t):
    h, t = divmod(t, 3600); m, s = divmod(t, 60)
    return f'{int(h)}:{int(m):02d}:{s:05.2f}'


# стили субтитров (чередуются по роликам): шрифт, размер, слов в строке, цвет текущего слова, цвет ключевых, обводка, свечение.
# mode: karaoke — текущее слово выделено; box — плашка под текущим словом; reveal — слова появляются по мере речи;
# line — спокойная строка без выделения (MKBHD/Zack D. Films); boxline — строка на полупрозрачной подложке (Jeff Su);
# hl — строка на маркере (Colin & Samir). anim — как строка появляется. Шрифты Google лежат в assets/fonts.
SUB_STYLES = {
    'karaoke':   dict(font='Arial', size=84, n=3, cur='&H00D8FF&', kw='&HFFD27A&', bord=6),
    'box':       dict(font='Arial Black', size=78, n=3, cur='&H111111&', kw='&H00D8FF&', bord=5, boxc='&H00D8FF&'),
    'pop':       dict(font='Impact', size=118, n=1, cur='&HFFFFFF&', kw='&H3CE6A0&', bord=8, upper=True),
    'neon':      dict(font='Segoe UI Black', size=82, n=3, cur='&HFF6BF0&', kw='&H00F0FF&', bord=4, blur=6, glow='&HFF00C8&'),
    'punch':     dict(font='Impact', size=100, n=2, cur='&H3CE6A0&', kw='&H00D8FF&', bord=7, upper=True),
    'hormozi':   dict(font='Montserrat', size=90, n=2, cur='&H00E5FF&', kw='&H3CE6A0&', bord=8, upper=True, anim='bounce'),
    'minimal':   dict(font='Montserrat', size=54, n=3, kw='&H00D8FF&', bord=0, shad=4, upper=True, mode='line', anim='none'),
    'clean':     dict(font='Arial', size=60, n=4, kw='&HFFFFFF&', bord=3, shad=0, mode='line', anim='fade'),
    'greybox':   dict(font='Roboto Condensed', size=56, n=4, kw='&H00D8FF&', bord=12, shad=0, mode='boxline', boxc='&H50303030', anim='fade'),
    'marker':    dict(font='Rubik', size=70, n=3, kw='&H2A2AE0&', bord=14, shad=0, mode='hl', boxc='&H0000E5FF', anim='slide'),
    'reveal':    dict(font='Unbounded', size=66, n=3, cur='&HFFFFFF&', kw='&H00E5FF&', bord=6, upper=True, mode='reveal', anim='none'),
    'beast':     dict(font='Rubik', size=100, n=2, cur=['&H00E5FF&', '&H3CE6A0&', '&HFFB43C&', '&H5A5AFF&'], kw='&H00E5FF&', bord=10, upper=True, tilt=True),
    'editorial': dict(font='Montserrat', size=48, n=3, kw='&H00E5FF&', bord=0, shad=3, upper=True, mode='line', anim='fade'),
    'hand':      dict(font='Caveat', size=124, n=3, cur='&HB469FF&', kw='&H00E5FF&', bord=5, anim='bounce'),
    'soft':      dict(font='Nunito', size=78, n=3, cur='&H222222&', kw='&HB469FF&', bord=5, lower=True, boxc='&HD7B4FF&'),
    'sport':     dict(font='Exo 2', size=86, n=2, cur='&H00E5FF&', kw='&H3CE6A0&', bord=7, upper=True, italic=True, anim='slide'),
}
SUB_DEFAULT = dict(cur='&HFFFFFF&', blur=0, upper=False, lower=False, italic=False, shad=2, mode='karaoke', anim='pop')
FONTS = os.path.join(HERE, 'assets', 'fonts').replace('\\', '/').replace(':', r'\:')

# подача хука и призыва (по разбору топ-аккаунтов: большие анимированные плашки там почти не встречаются).
# badge — старая анимированная плашка VideoRils, теперь редкая; none — хук только голосом.
HOOK_LOOKS = ['marker', 'blackbox', 'plain', 'twotone', 'none', 'redtitle', 'marker', 'badge', 'blackbox', 'twotone']
HOOK_STYLES = [
    'Style: Hmarker,Montserrat,70,&H00111111,&H00111111,&H0000E5FF,&H0000E5FF,-1,0,0,0,100,100,0,0,3,16,0,8,80,80,250,1',
    'Style: Hblackbox,Arial,62,&H00FFFFFF,&H00FFFFFF,&H40000000,&H40000000,-1,0,0,0,100,100,0,0,3,16,0,8,80,80,250,1',
    'Style: Hplain,Montserrat,66,&H00FFFFFF,&H00FFFFFF,&H00000000,&H90000000,-1,0,0,0,100,100,0,0,1,0,5,8,80,80,250,1',
    'Style: Htwotone,Montserrat,96,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,6,0,8,60,60,240,1',
    'Style: Hredtitle,Oswald,118,&H002D2DE6,&H002D2DE6,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,6,3,8,60,60,240,1',
]


def hook_look(plan):
    seed = sum(map(ord, os.path.basename(plan['out'])))
    return plan.get('hook_look') or HOOK_LOOKS[seed % len(HOOK_LOOKS)]


def _title(look, text, sub, a, b):
    """Хук/призыв текстом в выбранной подаче (marker/blackbox/plain/twotone/redtitle)"""
    st = 'H' + ('blackbox' if look in ('none', 'badge') else look)
    text = re.sub(r'\s+', ' ', text.replace('\n', ' ')).strip()
    if look in ('twotone', 'redtitle'):
        text = text.upper()
    if look == 'twotone':                        # первое слово жёлтое, остальное белое (как у Jeff Su)
        w = text.split(' ', 1)
        text = r'{\c&H00E5FF&}' + w[0] + r'{\c&HFFFFFF&}' + (r'\N' + w[1] if len(w) > 1 else '')
    if sub:
        text += r'\N{\fs40\c&HFFFFFF&\bord0\shad3}' + sub if look == 'twotone' else r'\N{\fs40}' + sub
    anim = r'{\fad(180,120)}' if look == 'plain' else r'{\fscx60\fscy60\t(0,160,\fscx106\fscy106)\t(160,260,\fscx100\fscy100)\fad(0,150)}'
    return f'Dialogue: 1,{ts(a)},{ts(b)},{st},,0,0,0,,{anim}{text}'


def ass(ws, keywords, path, hook=None, credit=None, dur=0, margin_v=400, style='karaoke', look='marker', cta=None):
    S = dict(SUB_DEFAULT, **SUB_STYLES.get(style, SUB_STYLES['karaoke']))
    mode = S['mode']
    kw = [norm(k) for k in keywords]
    lim = max(14, min(26, int(16 * 84 / S['size'])))   # мелкий шрифт — больше букв в строке
    lines, cur = [], []
    for w in ws:
        cur.append(w)
        n = sum(len(x['w']) for x in cur)
        if len(cur) >= S['n'] or n >= lim or re.search(r'[.,!?:—»]$', w['w']):
            lines.append(cur); cur = []
    if cur: lines.append(cur)
    base = '&H111111&' if mode == 'hl' else '&HFFFFFF&'
    if mode in ('boxline', 'hl'):
        oc, bs = S['boxc'], 3
    else:
        oc, bs = (S['glow'].replace('&H', '&H00', 1).rstrip('&') if S.get('glow') else '&H00000000'), 1
    prim = '&H00111111' if mode == 'hl' else '&H00FFFFFF'
    out = ['[Script Info]', 'ScriptType: v4.00+', 'PlayResX: 1080', 'PlayResY: 1920', '',
           '[V4+ Styles]',
           'Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding',
           f"Style: S,{S['font']},{S['size']},{prim},{prim},{oc},&H64000000,-1,{-1 if S['italic'] else 0},0,0,100,100,0,0,{bs},{S['bord']},{S['shad']},2,60,60,{margin_v},1",
           *HOOK_STYLES,
           'Style: C,Arial,24,&H50FFFFFF,&H50FFFFFF,&HC0000000,&HC0000000,0,0,0,0,100,100,0,0,3,5,0,7,24,24,22,1', '',
           '[Events]', 'Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text']
    blur = rf"{{\blur{S['blur']}}}" if S['blur'] else ''
    ANIM = {'pop': r'{\fscx130\fscy130\t(0,120,\fscx100\fscy100)}' if S['n'] == 1 else r'{\fscx85\fscy85\t(0,100,\fscx100\fscy100)}',
            'bounce': r'{\fscx70\fscy70\t(0,90,\fscx112\fscy112)\t(90,180,\fscx100\fscy100)}',
            'slide': r'{\fscx135\t(0,130,\fscx100)\fad(90,0)}', 'fade': r'{\fad(140,0)}', 'none': ''}
    for i, ln in enumerate(lines):
        s = ln[0]['s']; e = lines[i + 1][0]['s'] if i + 1 < len(lines) else ln[-1]['e'] + 0.4
        e = min(e, ln[-1]['e'] + 0.6)
        col = S['cur'][i % len(S['cur'])] if isinstance(S['cur'], list) else S['cur']
        tilt = r'{\frz%d}' % (-3, 2, 0)[i % 3] if S.get('tilt') else ''

        def txt(x):
            t = re.sub('[«»"“”„]', '', x['w'])            # кавычки рвутся между строками («…» без пары) — в субтитрах не нужны
            t = t.rstrip('.,') if x is ln[-1] else t
            return t.upper() if S['upper'] else t.lower() if S['lower'] else t

        key = lambda x: any(norm(x['w']).startswith(k) for k in kw)
        if mode in ('line', 'boxline', 'hl'):     # спокойная строка: только ключевые слова своим цветом
            parts = [rf"{{\c{S['kw']}}}" + txt(x) + rf"{{\c{base}}}" if key(x) else txt(x) for x in ln]
            out.append(f'Dialogue: 0,{ts(s)},{ts(e)},S,,0,0,0,,{blur}{ANIM[S["anim"]]}{" ".join(parts)}')
            continue
        # строка «выскакивает», текущее слово выделено, ключевые слова — своим цветом и подпрыгивают с наклоном
        for wi, cw in enumerate(ln):
            ws_ = s if wi == 0 else cw['s']
            we = ln[wi + 1]['s'] if wi + 1 < len(ln) else e
            parts = []
            for xi, x in enumerate(ln):
                t = txt(x)
                if mode == 'reveal' and xi > wi:  # ещё не сказанное — невидимо, но место держит (строка не прыгает)
                    parts.append(r'{\alpha&HFF&}' + t + r'{\alpha&H00&}')
                elif x is cw and key(x):         # ключевое слово в момент произношения: прыжок + наклон
                    parts.append(rf"{{\c{S['kw']}\fscx100\fscy100\frz0\t(0,90,\fscx140\fscy140\frz-4)\t(90,220,\fscx116\fscy116\frz-2)}}" + t
                                 + rf'{{\c{base}\fscx100\fscy100\frz0}}')
                elif x is cw and S.get('boxc'):  # плашка под текущим словом
                    parts.append(rf"{{\c{col}\3c{S['boxc']}\bord16\shad0\fscx108\fscy108}}" + t
                                 + rf"{{\c&HFFFFFF&\3c&H000000&\bord{S['bord']}\shad{S['shad']}\fscx100\fscy100}}")
                elif x is cw:
                    parts.append(rf"{{\c{col}\fscx112\fscy112}}" + t + rf'{{\c{base}\fscx100\fscy100}}')
                elif key(x):
                    parts.append(rf"{{\c{S['kw']}}}" + t + rf'{{\c{base}}}')
                else:
                    parts.append(t)
            pop = ANIM[S['anim']] if wi == 0 else ''
            out.append(f'Dialogue: 0,{ts(ws_)},{ts(we)},S,,0,0,0,,{blur}{tilt}{pop}{" ".join(parts)}')
    if credit:                                   # автор оригинала — на экране весь ролик
        out.append(f'Dialogue: 2,{ts(0)},{ts(dur)},C,,0,0,0,,{credit}')
    if hook and look != 'none':                  # хук-заголовок сверху в первые секунды
        out.append(_title(look, hook['text'], hook.get('sub', '') if look == 'twotone' else '', 0, float(hook.get('dur', 3.2))))
    if cta and cta.get('text'):                  # призыв в конце — той же подачей
        t0 = max(0.0, dur - float(cta.get('dur', 3.5)))
        out.append(_title(look, cta['text'], cta.get('site', ''), t0, dur))
    open(path, 'w', encoding='utf-8-sig').write('\n'.join(out))


def act_frames(src, start, secs, fg, blurred):
    """Кадры чужого видео в раскладке «на весь экран» (1080x1920 в 10 раз меньше, серые), 2 кадра в секунду ролика:
    кадр k = секунда k/2 готового ролика. По ним видно, где в кадре движение и детали."""
    import glob, numpy as np
    from PIL import Image
    tmp = os.path.join(os.path.dirname(os.path.abspath(src)), '_spot_%d.png')
    clean = lambda: [os.remove(f) for f in glob.glob(tmp.replace('%d', '*'))]
    clean()
    chain = (f"fps=2,setsar=1,split[s1][s2];[s1]{blurred(1080, 1920)}[bg];[s2]{fg}[f];[bg][f]overlay=(W-w)/2:(H-h)/2,"
             f"scale=108:192,format=gray")
    n = int(secs * 2) + 1
    subprocess.run(['ffmpeg', '-y', '-v', 'error', '-stream_loop', '-1', '-ss', str(start), '-i', src, '-filter_complex', chain,
                    '-frames:v', str(n), tmp], check=True)
    fr = [np.asarray(Image.open(tmp % k), dtype=np.float32) for k in range(1, n + 1) if os.path.exists(tmp % k)]
    clean()
    return np.stack(fr) if fr else None


def activity(st):
    """Карта «занятости» кадра: движение во времени + детали"""
    import numpy as np
    grad = np.abs(np.diff(st, axis=1, prepend=st[:, :1])).mean(0) + np.abs(np.diff(st, axis=2, prepend=st[:, :, :1])).mean(0)
    return (st.std(0) if len(st) > 1 else 0) + 0.5 * grad


def pip_spot(st, d, default):
    """Куда поставить кружок аватара: место, где меньше всего движения и деталей. Места — только там, где кружок
    не лезет на субтитры (низ ~1100) и плашки (верх до ~480). default = (сторона, y) из раскладки — при равенстве берём её."""
    import numpy as np
    if st is None or len(st) < 3:
        return default
    act = activity(st)
    yy, xx = np.mgrid[0:192, 0:108]
    best = None
    for side in ('left', 'right'):
        px = 40 if side == 'left' else 1080 - d - 40
        for py in (520, 1150, 1330, 1500):
            py = min(py, 1880 - d)
            if py < 1110 and py + d > 900:       # между плашкой и субтитрами влезает только небольшой кружок
                continue
            m = np.hypot(xx - (px + d / 2) / 10, yy - (py + d / 2) / 10) < d / 20
            score = float(act[m].mean()) * (0.97 if (side, py) == default else 1.0)
            if best is None or score < best[0]:
                best = (score, side, py)
    return best[1], best[2]


SPOTS_Y = (520, 1150, 1250, 1350, 1450, 1530)


def pip_path(st, L, dur, d, default, rnd):
    """Маршрут кружка: [(t, сторона, y)] — каждые 6–10 с новое место, всегда спокойное в этом отрезке и не то же самое"""
    import numpy as np
    out, t, prev = [], L, None
    while t < dur - 4 or not out:
        t1 = min(dur, t + rnd.uniform(6, 10))
        win = st[int(t * 2):int(t1 * 2) + 1] if st is not None else None
        cands = []
        for side in ('left', 'right'):
            px = 40 if side == 'left' else 1080 - d - 40
            for py in SPOTS_Y:
                py = min(py, 1880 - d)
                if py < 1110 and py + d > 900:   # между плашкой и субтитрами — только маленький кружок
                    continue
                if win is not None and len(win) >= 2:
                    act = activity(win); yy, xx = np.mgrid[0:act.shape[0], 0:act.shape[1]]
                    m = np.hypot(xx - (px + d / 2) / 10, yy - (py + d / 2) / 10) < d / 20
                    sc = float(act[m].mean())
                else:
                    sc = rnd.random() + (0 if (side, py) == default else 0.3)
                cands.append((sc, side, py))
        if prev:                                 # смена стороны — желательно: штраф тому же краю
            cands = [(sc * (1.6 if sd == prev[0] else 1.0), sd, y) for sc, sd, y in cands]
        cands.sort()
        cands = [c for c in cands if (c[1], c[2]) != prev and (not prev or abs(c[2] - prev[1]) >= 150 or c[1] != prev[0])] or cands
        sc, side, py = cands[1] if len(cands) > 1 and rnd.random() < 0.3 else cands[0]   # иногда второе место — чтобы маршруты не повторялись
        out.append((t if out else L, side, py)); prev = (side, py)
        t = t1
    return out


def pip_pulses(L, dur, rnd):
    """1–2 момента, когда кружок на ~2 с становится крупнее (в разных роликах — по-разному)"""
    n = rnd.choice((1, 2, 2))
    out = []
    for _ in range(20):
        if len(out) >= n: break
        a = rnd.uniform(L + 3, max(L + 3.1, dur - 5))
        if all(abs(a - b) > 6 for b, _ in out):
            out.append((a, rnd.uniform(1.3, 1.6)))
    return sorted(out)


def card_y(st, a, b, rh):
    """Карточка высотой rh: внизу (как раньше) или вверху — где в секунды a..b в чужом видео спокойнее"""
    if st is None:
        return 1920 - rh
    i, j = max(0, int(a * 2)), max(int(a * 2) + 2, int(b * 2) + 1)
    act = activity(st[i:j] if len(st[i:j]) > 1 else st)
    top, bot = float(act[:rh // 10].mean()), float(act[(1920 - rh) // 10:].mean())
    return 40 if top < bot * 0.85 else 1920 - rh  # вверх — только если там заметно спокойнее


def check_av(path):
    """05.11: звук не длиннее видео. Зацикленный исходник раньше дописывал ~20 с лишнего звука (№11, №36, №38) — такой ролик не выпускаем"""
    pr = lambda *a: subprocess.check_output(['ffprobe', '-v', 'error', *a, '-of', 'csv=p=0', path], text=True).strip().split(',')
    vd = float(pr('-select_streams', 'v:0', '-show_entries', 'stream=duration')[0])
    sr, pk = pr('-select_streams', 'a:0', '-count_packets', '-show_entries', 'stream=sample_rate,nb_read_packets')
    ad = int(pk) * 1024 / int(sr)
    if abs(ad - vd) > 1.0:
        raise RuntimeError(f'звук {ad:.1f} с при видео {vd:.1f} с — сборка битая: {path}')


def react_base(plan, work, L, dur):
    """Склейка «реакции»: layout split — видео сверху, аватар снизу; pip — видео на весь экран, аватар кружком; side — аватар слева.
    Первые L секунд звучит оригинал (аватар «смотрит»), дальше голос аватара, оригинал тихо фоном."""
    r = plan['react']
    extra = []                                   # доп. картинки-входы (маска круга для pip_simple)
    src = os.path.abspath(r['src'])
    w, h = map(int, subprocess.check_output(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries',
                                             'stream=width,height', '-of', 'csv=p=0', src]).decode().strip().split(',')[:2])
    av = f"[0:v]fps=30,tpad=start_duration={L}:start_mode=clone,setsar=1"
    full = r.get('intro') == 'full'              # первые L сек — только чужое видео (стоп-скролл), потом аватар выезжает снизу
    vert = h > w
    cover = lambda W, H: f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}"
    blurred = lambda W, H: f"{cover(W, H)},boxblur=25,eq=brightness=-0.2"
    if r.get('layout') == 'pip':                 # видео на весь экран, аватар — круг в углу (выскакивает после L)
        d = int(r.get('pip_d', 440)); py = int(r.get('pip_y', 1120)); ay = int(r.get('pip_avatar_y', 180))
        cz = int(r.get('pip_crop', 1080))         # мини-кружок: кадр ближе к лицу
        bob = int(r.get('bob', 0))               # мини-аватар «болтается»: плавно покачивается в углу
        fg = cover(1080, 1920) if vert else "scale=-2:1300,crop=1080:1300"   # горизонтальное — крупно, с обрезкой боков
        rnd = random.Random(sum(map(ord, os.path.basename(plan['out']))))
        st = None
        if r.get('pip_auto', True):              # кружок и карточки — туда, где в чужом видео ничего не происходит
            try:
                st = act_frames(src, float(r.get('src_start', 0)), dur, fg, blurred)
                plan['_act'] = st
            except Exception as e:
                print('карту движения не построил, кружок по раскладке:', e)
        # пользователь 2026-11-02: «аватар всегда на одном месте» — кружок переезжает по кадру и на пару секунд крупнеет
        path = pip_path(st, L, dur, d, (r.get('pip_side', 'right'), py), rnd)
        simple = bool(r.get('pip_simple'))      # длинный ролик (long.py): круг маской-картинкой, без geq по пикселям — в разы быстрее
        pulses = [] if simple else pip_pulses(L, dur, rnd)
        r['pip_side'] = path[0][1]
        print('кружок аватара:', [(round(t, 1), sd, y) for t, sd, y in path], '| крупнее:', [(round(a, 1), round(k, 2)) for a, k in pulses])
        kmax = max([k for _, k in pulses] + [1.0])
        M = int(d * kmax) // 2 * 2 + 2           # холст под самый большой размер
        sm = lambda e: f"(({e})*({e})*(3-2*({e})))"
        def size(T):                             # текущий диаметр
            return f"({d}*(1" + ''.join(f"+{k - 1:.3f}*{sm(f'clip(({T}-{a:.2f})/0.3,0,1)*clip(({a + 2.2:.2f}-{T})/0.3,0,1)')}" for a, k in pulses) + "))"
        cxs = [40 + d / 2 if sd == 'left' else 1040 - d / 2 for _, sd, _ in path]
        cys = [y + d / 2 for _, _, y in path]
        def move(vals, T):                       # плавный переезд между местами (0.5 с)
            return f"({vals[0]:.0f}" + ''.join(f"+({vals[i] - vals[i - 1]:.0f})*{sm(f'clip(({T}-{path[i][0]:.2f})/0.5,0,1)')}" for i in range(1, len(path))) + ")"
        S, CX, CY = size('t'), move(cxs, 't'), move(cys, 't')
        g = f"(({S}-{d})/2)"                      # рост — внутрь кадра (от края к центру и вниз, не на субтитры)
        cx = f"({CX}+{g}*if(lt({CX},540),1,-1))"
        cy = f"min({CY}+{g},1900-{S}/2)"
        ent = f"if(lt(t,{L}),1,clip(1-(t-{L})/0.35,0,1))"
        if r.get('enter') == 'side':             # въезжает сбоку
            xe = f"{cx}-{M / 2}+{ent}*if(lt({CX},540),-1200,1200)+{bob / 2}*sin(2*PI*t/3.7)"
            ye = f"{cy}-{M / 2}+{bob}*sin(2*PI*t/2.6)"
        else:                                    # выезжает снизу
            xe = f"{cx}-{M / 2}+{bob / 2}*sin(2*PI*t/3.7)"
            ye = f"{cy}-{M / 2}+{ent}*(1920+{M}-{cy})+{bob}*sin(2*PI*t/2.6)"
        ST = size('T')
        smp = lambda pl: f"{pl}(W/2+(X-W/2)*{M}/{ST},H/2+(Y-H/2)*{M}/{ST})"
        v = f"[1:v]fps=30,setsar=1,split[s1][s2];[s1]{blurred(1080, 1920)}[bg];[s2]{fg}[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2[base];"
        if simple:
            from PIL import Image, ImageDraw
            mk = Image.new('L', (M, M), 0); ImageDraw.Draw(mk).ellipse((2, 2, M - 3, M - 3), fill=255)
            extra.append(os.path.abspath(os.path.join(work, 'pip_mask.png'))); mk.save(extra[-1])
            v += (f"{av},crop={cz}:{cz}:{(1080 - cz) // 2}:{ay},scale={M}:{M},format=yuva420p[avs];"
                  f"[2:v]format=gray,scale={M}:{M}[mk];[avs][mk]alphamerge[pip];")
        else:
            v += (f"{av},crop={cz}:{cz}:{(1080 - cz) // 2}:{ay},scale={M}:{M},format=yuva444p,"
                  f"geq=lum='{smp('lum')}':cb='{smp('cb')}':cr='{smp('cr')}':a='if(lt(hypot(X-W/2,Y-H/2),{ST}/2-2),255,0)'[pip];")
        ring = r.get('ring')                     # цветная обводка: круг на 12 px больше под аватаром, растёт вместе с ним
        if ring and simple:
            from PIL import Image, ImageDraw, ImageColor
            R = M + 12
            rg = Image.new('RGBA', (R, R), (0, 0, 0, 0)); ImageDraw.Draw(rg).ellipse((0, 0, R - 1, R - 1), fill=ImageColor.getrgb(ring) + (255,))
            extra.append(os.path.abspath(os.path.join(work, 'pip_ring.png'))); rg.save(extra[-1])
            v += (f"[3:v]format=rgba[rg];"
                  f"[base][rg]overlay='{xe}-6':'{ye}-6':eval=frame[base2];[base2][pip]overlay='{xe}':'{ye}':eval=frame[v]")
        elif ring:
            R = M + 12
            v += (f"color=c={ring}:s={R}x{R}:r=30,format=yuva444p,geq=lum='lum(X,Y)':cb='cb(X,Y)':cr='cr(X,Y)':"
                  f"a='if(lt(hypot(X-W/2,Y-H/2),{ST}/2+5),255,0)'[rg];"
                  f"[base][rg]overlay='{xe}-6':'{ye}-6':eval=frame:shortest=1[base2];[base2][pip]overlay='{xe}':'{ye}':eval=frame[v]")
        else:
            v += f"[base][pip]overlay='{xe}':'{ye}':eval=frame[v]"
    elif r.get('layout') == 'side':              # аватар слева, видео справа
        lw = int(r.get('avatar_w', 486)); rw = 1080 - lw
        v = (f"{av},crop={lw}:1920:{(1080 - lw) // 2}:0[l];"
             f"[1:v]fps=30,setsar=1,split[s1][s2];[s1]{blurred(rw, 1920)}[bg];"
             f"[s2]scale={rw}:-2[fg];[bg][fg]overlay=0:(H-h)/2,setsar=1[r];[l][r]hstack[v]")
    else:                                        # видео сверху, аватар снизу
        top = int(r.get('top_h', 1020)); ay = int(r.get('avatar_y', 330)); T = 0.35; y0 = (1920 - top) // 2
        if vert:                                 # вертикальное — целиком, по бокам размытый фон
            tv = f"split[t1][t2];[t1]{blurred(1080, top)}[tb];[t2]scale=-2:{top}[tf];[tb][tf]overlay=(W-w)/2:0"
        else:
            tv = cover(1080, top)
        v = f"[1:v]fps=30,setsar=1,split=3[s1][s2][s3];[s1]{blurred(1080, 1920)}[bg];[s2]{tv}[top];{av},crop=1080:{1920 - top}:0:{ay}[bot];"
        if full and not vert:                    # горизонтальное: в начале по центру крупно, потом уезжает наверх
            v += (f"[s3]nullsink;[bg][bot]overlay=0:'if(lt(t,{L}),1920,max({top},1920-(t-{L})*{1920 - top}/{T}))':eval=frame[b1];"
                  f"[b1][top]overlay=0:'if(lt(t,{L}),{y0},max(0,{y0}-(t-{L})*{y0}/{T}))':eval=frame[v]")
        elif full:                               # вертикальное: в начале на весь экран, потом раскладка
            v += (f"[bg][bot]overlay=0:{top}[b1];[b1][top]overlay=0:0[sp];[s3]{cover(1080, 1920)}[fs];"
                  f"[sp][fs]overlay=0:0:enable='lt(t,{L})'[v]")
        else:
            v += f"[s3]nullsink;[bg]nullsink;[top][bot]vstack[v]"
    bg = float(r.get('bg_volume', 0.08))
    lead = float(r.get('lead_volume', 0.7))
    # звук чужого ролика сперва выравниваем по громкости (громкая музыка/крики/шум не перекрывают Host), потом: начало — 0.7, под голосом — фоном
    # asetpts: исходник короче (src_start+dur > длины) зацикливается, время скачет назад → amix дописывал лишние ~15–20 с звука (№36, №38 04.11)
    a = (f"[1:a]asetpts=N/SR/TB,loudnorm=I=-20:TP=-3:LRA=7,volume='if(lt(t,{L}),{lead},{bg})':eval=frame[sa];[0:a]adelay={int(L * 1000)}|{int(L * 1000)}[aa];"
         f"[sa][aa]amix=inputs=2:normalize=0:duration=longest[a]")
    out = os.path.join(work, 'react.mp4')
    subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', plan['video'], '-stream_loop', '-1', '-ss', str(r.get('src_start', 0)), '-i', src,
                    *sum((['-loop', '1', '-i', x] for x in extra), []),
                    '-filter_complex', v + ';' + a, '-map', '[v]', '-map', '[a]', '-t', f'{dur:.2f}',
                    '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '16', '-c:a', 'aac', '-b:a', '192k', out], check=True)
    check_av(out)
    return out


# ключевое слово (основа) → эффект; срабатывает само, если слово прозвучало
KW_FX = {'money': ['деньг', 'денег', 'миллион', 'миллиард', 'доллар', 'рубл', 'заработ', 'богат', 'бесплат', 'деше', 'дорог', 'тысяч', 'зарплат', 'прибыл'],
         'fire': ['огон', 'огня', 'горит', 'жар', 'пожар', 'взорв', 'взрыв', 'мощн', 'бомб', 'топ'],
         'mind': ['шок', 'невероят', 'безум', 'мозг', 'гениал', 'невозмож', 'обман', 'иллюз', 'секрет', 'фейк'],
         'hearts': ['любо', 'любл', 'сердц', 'мил', 'обожа', 'нежн'],
         'spark': ['получил', 'идеальн', 'красив', 'победи', 'рекорд', 'лучш', 'волшеб', 'магия'],
         'wow': ['страшн', 'опасн', 'жутк', 'ужас', 'риск'],
         'check': ['правильн', 'точно']}
KW_FX_EN = {'money': ['money', 'million', 'billion', 'dollar', 'cash', 'rich', 'paid', 'free', 'cheap', 'expensive', 'salary', 'profit'],
            'fire': ['fire', 'burn', 'explod', 'blast', 'insane', 'bomb'],
            'mind': ['shock', 'unbeliev', 'incredib', 'crazy', 'brain', 'genius', 'impossib', 'illusion', 'secret', 'fake'],
            'hearts': ['love', 'heart', 'cute', 'adorab'],
            'spark': ['perfect', 'beautiful', 'record', 'magic', 'flawless'],
            'wow': ['scary', 'danger', 'terrif', 'creepy', 'risk'],
            'check': ['correct', 'exactly']}
BADGE_STYLES = ['neon', 'fire', 'glass', 'sticker', 'ticker']


def decorations(plan, ws, work, dur):
    """Плашка-хук в начале, плашка-призыв в конце (стили VideoRils, по очереди) + эмодзи-эффекты на ключевых словах.
    Возвращает (оверлеи [(mov, t0, y, тип)], звуки [(категория, t, громкость)]). Любой сбой — ролик без украшения, а не без ролика."""
    import fx
    seed = sum(map(ord, os.path.basename(plan['out'])))
    ovl, snd = [], []
    try:
        if plan.get('hook') and hook_look(plan) == 'badge':   # анимированная плашка — только в своей подаче, иначе хук текстом в ass()
            st = BADGE_STYLES[seed % len(BADGE_STYLES)]
            h = plan['hook'] if isinstance(plan['hook'], dict) else {'text': plan['hook']}
            ovl.append((fx.badge(st, h['text'].replace('\n', ' ').upper(), h.get('sub') or ('watch till the end' if plan.get('lang') == 'en' else 'смотри до конца'), float(h.get('dur', 3.0)),
                                 os.path.abspath(os.path.join(work, 'b_hook.mov'))), 0.0, fx.BADGE_Y, 'hook'))
            snd.append(('reels_hook', 0.0, 0.35))
        cta = plan.get('cta_badge')
        if cta and cta.get('text') and hook_look(plan) == 'badge':
            st = BADGE_STYLES[(seed + 2) % len(BADGE_STYLES)]
            t0 = max(0.0, dur - float(cta.get('dur', 3.5)))
            ovl.append((fx.badge(st, cta['text'].upper(), cta.get('site') or ('follow for more' if plan.get('lang') == 'en' else TG_LINK), dur - t0,
                                 os.path.abspath(os.path.join(work, 'b_cta.mov'))), t0, fx.BADGE_Y, 'cta'))
            snd.append(('notification', t0, 0.4))
    except Exception as e:
        print('плашка не вышла:', e)
    want = [(it['kind'], it['at']) for it in plan.get('fx', []) if it.get('kind') in fx.KINDS]   # что выбрал сценарист
    hits = []
    for kind, at in want:
        try: hits.append((ws[find(ws, at)]['s'], kind))
        except ValueError: pass
    for w in ws:                                  # плюс сами по ключевым словам
        nw = norm(w['w'])
        for kind, stems in (KW_FX_EN if plan.get('lang') == 'en' else KW_FX).items():
            if any(nw.startswith(x) for x in stems):
                hits.append((w['s'], kind)); break
    hits.sort()
    picked, last = [], -9
    for t, kind in hits:                          # не чаще раза в 3.5 с, не больше 5 за ролик, не поверх хука и призыва; каждый эффект — один раз
        if t - last >= 3.5 and 3.0 < t < dur - 3.6 and len(picked) < 5 and kind not in [k for _, k in picked]:
            picked.append((t, kind)); last = t
    for k, (t, kind) in enumerate(picked):
        try:
            mov, d = fx.render(kind, os.path.abspath(os.path.join(work, f'fx{k}.mov')), seed + k)
            ovl.append((mov, max(0.0, t - 0.1), 0, 'fx'))
            snd.append((fx.KINDS[kind][3], max(0.0, t - 0.1), 0.45))
        except Exception as e:
            print('эффект не вышел:', kind, e)
    print('украшения:', [o[3] for o in ovl], [k for _, k in picked])
    return ovl, snd


def main(plan_path):
    plan = json.load(open(plan_path, encoding='utf-8'))
    os.chdir(HERE)
    work = os.path.join('work', os.path.splitext(os.path.basename(plan['out']))[0])
    os.makedirs(work, exist_ok=True)
    speed = float(plan.get('speed', 1.0))
    if speed != 1.0:                             # ускоряем видео и голос вместе — губы не разъезжаются, тон не меняется
        fast = os.path.join(work, 'fast.mp4')
        subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', plan['video'], '-filter_complex',
                        f'[0:v]setpts=PTS/{speed}[v];[0:a]atempo={speed}[a]', '-map', '[v]', '-map', '[a]',
                        '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '16', '-c:a', 'aac', '-b:a', '192k', fast], check=True)
        plan['video'] = fast
    ws, text = words_of(plan['video'], plan.get('fix', {}), plan.get('script'), plan.get('lang', 'ru'))
    json.dump(ws, open(os.path.join(work, 'words.json'), 'w', encoding='utf-8'), ensure_ascii=False)
    print('распознано:', text)
    dur = float(subprocess.check_output(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', plan['video']]))
    if plan.get('react'):                        # формат «смотрите, что я нашла»: чужое видео + аватар
        L = float(plan['react'].get('lead', 3.0))
        for w in ws: w['s'] += L; w['e'] += L
        dur += L
        plan['video'] = react_base(plan, work, L, dur)
        plan['zoom'] = False

    # интервалы вставок
    ins, pos = [], 0
    for k, it in enumerate(plan['inserts']):
        if not it.get('at'):
            print('карточка без слова — пропускаю:', it.get('kind')); continue
        try:
            i = find(ws, it['at'], pos)
        except ValueError:                       # вставки могут идти не по порядку текста — ищем с начала
            try:
                i = find(ws, it['at'], 0)
            except ValueError:
                print('слово карточки не найдено в речи — пропускаю:', it['at']); continue
        j = None
        if it.get('until'):                      # 14.11: Whisper записал слово иначе («Релейтабл») — не роняем ролик, держим dur
            try:
                j = find(ws, it['until'], i + 1)
            except ValueError:
                print('конец карточки не найден в речи — ставлю по длительности:', it['until'])
        a = max(0.0, ws[i]['s'] - 0.05); b = ws[j]['s'] - 0.05 if j is not None else min(dur, ws[i]['s'] + it.get('dur', 2.5))
        ins.append((f'c{k}', it['kind'], it['args'], a, b)); pos = i
    for k, s in enumerate(plan.get('sounds', [])):   # звуки на фразах (смех, «дзынь», удар) — без карточки
        try:
            i = find(ws, s['at'], 0)
        except ValueError:
            print('слово звука не найдено в речи — пропускаю:', s['at']); continue
        ins.append((f's{k}', 'sound', s, ws[i]['s'], ws[i]['s']))
    # 14.11 (владелец: «однотипно, 3–4 текста сверху вниз»): на экране максимум ОДНА наша надпись + субтитры.
    # Карточки не встают поверх хука в начале и плашки-призыва в конце; у карточки-заголовка без второй строки.
    card_of = {f'c{k}': it for k, it in enumerate(plan['inserts'])}   # звук карточки — по её имени, а не по позиции
    h = plan.get('hook'); hook_end = float(h.get('dur', 3.0)) if isinstance(h, dict) else (3.0 if h else 0.0)
    c = plan.get('cta_badge'); cta_from = dur - float(c.get('dur', 3.5)) if isinstance(c, dict) and c.get('text') else dur + 1
    clash = {n for n, kind, args, a, b in ins if kind not in ('sound', 'still') and (a < hook_end + 0.3 or b > cta_from - 0.3)}
    if clash:
        print('карточки поверх хука/призыва — убираю:', sorted(clash))
        ins = [x for x in ins if x[0] not in clash]
    for n, kind, args, a, b in ins:
        if kind == 'title' and isinstance(args, dict): args.pop('sub', None)
    react = plan.get('react')
    region = (1080, 1920 - int(react.get('top_h', 1020))) if react else (1080, 1920)   # в «реакции» вставки — только на место аватара
    for n, kind, args, a, b in ins:              # карточка «views»: кадр из разбираемого ролика — сами, сценарист его не знает
        if kind == 'views' and react and not args.get('img'):
            try:
                th = os.path.join(work, n + '_th.jpg')
                subprocess.run(['ffmpeg', '-y', '-v', 'error', '-ss', str(float(react.get('src_start', 0)) + 1.5), '-i', os.path.abspath(react['src']),
                                '-frames:v', '1', '-vf', 'scale=520:-2', '-q:v', '4', th], check=True)
                import base64; args['img'] = base64.b64encode(open(th, 'rb').read()).decode()
            except Exception as e:
                print('кадр для карточки ролика не вышел:', e)
    pip = (react or {}).get('layout') == 'pip'
    PANEL = (1000, 850)                          # новые карточки (cards_pro) в «кружке» — панелью сверху, над субтитрами
    is_panel = lambda kind: pip and kind in cards.cards_pro.KINDS
    theme = plan.get('card_theme') or cards.THEME_NAMES[sum(map(ord, os.path.basename(plan['out']))) % len(cards.THEME_NAMES)]
    clips = cards.render([(n, kind, args, b - a) for n, kind, args, a, b in ins if kind not in ('broll', 'still', 'sound') and not is_panel(kind)], work, region,
                         clear=pip,               # «кружок»: текст прямо на видео, без подложки
                         theme=theme)
    clips.update(cards.render([(n, kind, args, b - a) for n, kind, args, a, b in ins if is_panel(kind)], work, PANEL,
                              clear=True, theme=theme, panel=True))
    bad = set()
    for n, kind, args, a, b in ins:              # стоковое видео по теме (Pexels через движок Лайт) — не нашлось: без вставки
        if kind == 'still':                      # 19.11 тест: стоп-кадр из разбираемого ролика вместо самого видео
            try:
                jpg = os.path.abspath(os.path.join(work, n + '.jpg')); mp4 = os.path.abspath(os.path.join(work, n + '.mp4'))
                subprocess.run(['ffmpeg', '-y', '-v', 'error', '-ss', str(args['t']), '-i', os.path.abspath(args['src']), '-frames:v', '1', '-q:v', '2', jpg], check=True)
                fr = int((b - a) * 30) + 2
                subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', jpg, '-vf',
                                f"scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,scale=2160:3840,"
                                f"zoompan=z='1+0.06*on/{fr}':d={fr}:x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':s=1080x1920:fps=30",
                                '-frames:v', str(fr), '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '18', '-pix_fmt', 'yuv420p', mp4], check=True)
                clips[n] = mp4
            except Exception as e:
                print('стоп-кадр не вышел:', e); bad.add(n)
        if kind == 'broll':
            import stock
            try:
                clips[n] = stock.broll(args['query'], b - a, os.path.abspath(os.path.join(work, n + '.mp4')))
            except Exception as e:
                print('сток не вышел:', args.get('query'), e); bad.add(n)
    if bad:
        plan['inserts'] = [it for k, it in enumerate(plan['inserts']) if f'c{k}' not in bad]   # имена c{k} — по исходному порядку
        ins = [x for x in ins if x[0] not in bad]
    clips = {n: os.path.abspath(p) for n, p in clips.items()}

    # punch-in: каждое предложение аватара — свой масштаб
    bounds = [0.0] + [w['e'] for w in ws if re.search(r'[.!?]$', w['w'])] + [dur]
    zexpr = '1'
    for n, (a, b) in enumerate(zip(bounds, bounds[1:])):
        if n % 2 and plan.get('zoom', True): zexpr = f'if(between(it,{a:.2f},{b:.2f}),1.14,{zexpr})'
    ovl, fxs = decorations(plan, ws, work, dur)    # анимированные плашки (хук/призыв) и эффекты на ключевых словах
    busy = [(a, b) for n, kind, args, a, b in ins if is_panel(kind)]     # эмодзи-эффект не лезет поверх панели с цифрами
    ovl = [o for o in ovl if not (o[3] == 'fx' and any(a - 1.0 <= o[1] <= b for a, b in busy))]
    look = hook_look(plan)
    print('подача хука:', look, '| субтитры:', plan.get('sub_style', 'karaoke'))
    hook = plan.get('hook')
    ass(ws, plan.get('keywords', []), os.path.join(work, 'subs.ass'), None if look == 'badge' else hook if isinstance(hook, dict) or not hook else {'text': hook},
        (plan.get('react') or {}).get('credit') or plan.get('credit'), dur, 820 if plan.get('react') else 400, plan.get('sub_style', 'karaoke'),
        look, None if look == 'badge' else plan.get('cta_badge'))

    seed = os.path.basename(plan['out'])
    sins = [x for x in ins if x[1] == 'sound']; ins = [x for x in ins if x[1] != 'sound']
    sfx = [(sound(card_of[n].get('sfx'), seed + n), a, 0.35) for n, _, _, a, _ in ins if n in card_of]
    sfx += [(sound(s['cat'], seed + n), a, float(s.get('vol', 0.5))) for n, _, s, a, _ in sins]
    sfx += [(sound(cat, seed + str(t)), t, vol) for cat, t, vol in fxs]
    lau = [x for x in sfx if os.sep + 'laugh' + os.sep in x[0]]   # смех — максимум раз за ролик и не в двух роликах подряд
    if lau:
        recent_laugh = any(os.sep + 'laugh' + os.sep in h for h in _hist()[-16:])
        drop = lau if recent_laugh else lau[1:]
        sfx = [x for x in sfx if x not in drop]
    try:                                         # запоминаем звуки ролика — следующий возьмёт другие
        json.dump((_hist() + [p for p, *_ in sfx])[-80:], open(SFX_HIST, 'w', encoding='utf-8'))
    except OSError:
        pass
    cmd = ['ffmpeg', '-y', '-v', 'error', '-i', os.path.abspath(plan['video'])]
    for n, *_ in ins: cmd += ['-i', clips[n]]
    for p, *_ in sfx: cmd += ['-i', p]
    for o in ovl: cmd += ['-i', o[0]]
    f = [f"[0:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,fps=30,"
         f"zoompan=z='{zexpr}':d=1:x='iw/2-iw/zoom/2':y='ih/2.6-ih/zoom/2.6':s=1080x1920:fps=30[v0]"]
    last = 'v0'
    for k, (n, kind, args, a, b) in enumerate(ins):
        rw, rh = (1080, 1920) if kind in ('broll', 'still') else PANEL if is_panel(kind) else region   # сток — на весь экран, карточки — на место аватара
        f.append(f"[{k + 1}:v]scale={rw}:{rh}:force_original_aspect_ratio=increase,crop={rw}:{rh},fps=30,format=yuva420p,fade=in:st=0:d=0.1:alpha=1,setpts=PTS-STARTPTS+{a:.2f}/TB[i{k}]")
        cy = 0 if kind in ('broll', 'still') else 120 if is_panel(kind) else card_y(plan.get('_act'), a, b, rh) if pip else 1920 - rh
        cx = (1080 - rw) // 2
        if kind not in ('broll', 'still') and not is_panel(kind) and cy != 1920 - rh:
            print('карточка вверху (внизу в эти секунды действие):', n)
        f.append(f"[{last}][i{k}]overlay={cx}:{cy}:enable='between(t,{a:.2f},{b:.2f})':shortest=0:eof_action=pass[v{k + 1}]")
        last = f'v{k + 1}'
    base_i = 1 + len(ins) + len(sfx)
    for k, (path_, t0, y, _) in enumerate(ovl):   # эффекты и плашки: прозрачные .mov, сдвинутые на своё время
        f.append(f"[{base_i + k}:v]setpts=PTS-STARTPTS+{t0:.2f}/TB[o{k}]")
        f.append(f"[{last}][o{k}]overlay=0:{y}:eof_action=pass[w{k}]")
        last = f'w{k}'
    f.append(f"[{last}]ass=subs.ass:fontsdir='{FONTS}'[vout]")
    amix = ['[0:a]volume=1.0[a0]']
    for k, (_, a, vol) in enumerate(sfx):
        amix.append(f"[{len(ins) + 1 + k}:a]volume={vol * SFX_GAIN:.3f},adelay={int(a * 1000)}|{int(a * 1000)}[s{k}]")
    amix.append(''.join(['[a0]'] + [f'[s{k}]' for k in range(len(sfx))]) + f'amix=inputs={len(sfx) + 1}:normalize=0:duration=first[aout]')
    fc = ';'.join(f + amix)
    open(os.path.join(work, 'filter.txt'), 'w', encoding='utf-8').write(fc)
    cmd += ['-filter_complex_script', 'filter.txt', '-map', '[vout]', '-map', '[aout]', '-t', f'{dur:.2f}',
            '-c:v', 'libx264', '-preset', 'medium', '-crf', '21', '-maxrate', '6M', '-bufsize', '12M', '-pix_fmt', 'yuv420p',
            '-movflags', '+faststart', '-c:a', 'aac', '-b:a', '160k',
            os.path.abspath(plan['out'])]
    subprocess.run(cmd, cwd=work, check=True)
    check_av(os.path.abspath(plan['out']))
    exp = dict(plan.get('exp', {}), out=plan['out'], dur=round(dur, 1),        # карточка эксперимента — что именно пробовали в этом ролике
               layout=(react or {}).get('layout', 'split') if react else 'talk', intro=(react or {}).get('intro', 'split'),
               sfx=sorted({os.path.basename(os.path.dirname(p)) for p, *_ in sfx}), cards=[k for _, k, *_ in ins])
    json.dump(exp, open(os.path.splitext(os.path.abspath(plan['out']))[0] + '.exp.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('готово:', plan['out'])


if __name__ == '__main__':
    main(sys.argv[1])
