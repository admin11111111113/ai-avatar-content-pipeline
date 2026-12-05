# Длинный ролик Host для YouTube (9–11 мин, 16:9): «10 роликов, которые залетели — и почему».
# 11.11 тест. Темы — наши лучшие шортсы (по сумме просмотров), каждый разбор глубже, чем в шортсе.
# Шаги с продолжением после сбоя (work/L{n}/): сценарий → HeyGen по куску на тему → монтаж каждого куска edit.py (вертикаль)
# → вертикаль в центре кадра 16:9 + номер и тема по бокам → склейка → YouTube «доступ по ссылке».
# python long.py [n]      — n = номер длинного ролика (по умолчанию 1)
import json, msvcrt, os, re, subprocess, sys, time
from pilot_common import CFG, HERE, log, claude, json_from
from config import HOST, HOST_EN, TG_LINK, TG_URL

N = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else 1
EN = '--en' in sys.argv                          # 11.11 владелец: длинные — ТОЛЬКО на английский канал
TAG = f'L{N}en' if EN else f'L{N}'
WORK = os.path.join(HERE, 'work', TAG)
OUT = os.path.join(HERE, 'out', f'{TAG}.mp4')
PICKS = {1: ['40', '54', '42', '56', '44', '57', '62', '49', '60', '65'],   # 10 разных авторов из топа по сумме просмотров (11.11)
         2: ['25', '15', '22', '6', '10', '12', '39', '5', '2', '3'],         # 17.11: следующие по просмотрам, без L1, авторы не повторяются
         3: ['9', '24', '38', '30', '70', '8', '68', '7', '72', '31'],
         4: ['98', '58', '32', '16', '105', '91', '18', '51', '97', '37']}   # 25.11: следующие по просмотрам, авторы не повторяются
PICK = PICKS[N]
LOOK = ('My Digital Twin Podcasting', 0)                              # разборы — образ с микрофоном, один на весь ролик
FONT = os.path.join(HERE, 'assets', 'fonts')
os.makedirs(WORK, exist_ok=True)


def J(name, data=None):
    p = os.path.join(WORK, name)
    if data is None:
        return json.load(open(p, encoding='utf-8')) if os.path.exists(p) else None
    json.dump(data, open(p, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    return data


def dur(f):
    return float(subprocess.check_output(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', f]))


def sources():
    st = json.load(open(os.path.join(HERE, 'pilot_state.json'), encoding='utf-8'))
    items = {i['id']: i for i in st['items']}
    out = []
    for i in PICK:
        it, pl = items[i], json.load(open(os.path.join(HERE, 'work', f'n{i}', 'plan.json'), encoding='utf-8'))
        out.append({'id': i, 'author': it['author'], 'url': it['src'], 'topic': it['topic'], 'old_tts': pl['tts'],
                    'src': pl['src'], 'src_start': pl.get('src_start', 0), 'src_dur': round(dur(os.path.join(HERE, pl['src'])), 1)})
    return out


PROMPT = """Ты — сценарист YouTube с 20-летним опытом, вывел десятки длинных роликов в топ. Пишешь длинный ролик (9–11 минут) для блога «Host • AI channel».
Host — цифровой аватар, говорит по-русски, от первого лица в женском роде, тепло, живо, с юмором. Аудитория — люди, которые хотят вести свой блог и зарабатывать на нём.

ФОРМАТ: «10 роликов, которые залетели — и почему». Это 10 разборов подряд, обратный отсчёт от №10 к №1. Перед каждым разбором 4 секунды
зритель видит сам чужой ролик, потом Host его разбирает (её голос — поверх ролика, он идёт фоном). У нас по каждому ролику уже вышел
короткий разбор (текст ниже) — это проверенные темы, но в длинном ролике разбор ГЛУБЖЕ: больше деталей, почему алгоритм толкнул, как снято,
какой приём забрать себе, примеры «в другой нише так же». Факты НЕ выдумывай: только то, что есть в старом тексте/названии, или общеизвестное.

УДЕРЖАНИЕ (главное в длинном ролике):
- Кусок №10 начинается со вступления на 2–3 фразы: крючок на весь ролик («№1 я сама пересматривала пять раз» — без обмана, по факту),
  что зритель получит, и сразу в №10. Без «привет, друзья», без «в этом видео».
- Порядок: сильный ролик на №10 (первые 30 секунд решают всё), самый сильный — №1. Расставь сам.
- В конце каждого куска — мостик-петля к следующему номеру (1 фраза: «а следующий приём — наоборот…»), кроме №1.
- Каждые 30–40 секунд — новая цифра, поворот или шутка. Фразы короткие, 3–12 слов. Одна шутка-самоирония про то, что она ИИ, — максимум 2 на весь ролик.
- В кусках №6 и №3 — по одной фразе «подпишись, если уже забрал хоть один приём» / своими словами (разными).
- №1 заканчивается итогом: 3 главных правила из всех десяти одной фразой каждое + призыв: «полные разборы и приёмы — в моём телеграме, ссылка в описании» + «подпишись».
- Тексты кусков РАЗНЫЕ по построению, не по одному шаблону.

ДЛИНА: всего 1450–1600 слов. Ролики короче 15 с — кусок 80–100 слов; остальные — 140–170 слов. №10 (со вступлением) и №1 (с итогом) — до 190 слов.
Текст "tts" — для озвучки: иностранные имена кириллицей как звучат («Ник Диджованни», «Мистер Бист»), цифры СЛОВАМИ, без эмодзи, без markdown.

На каждый кусок ещё:
- "hook": надпись сверху на первые 3 с, до 26 знаков, вида «№7 · ТАРАКАНЫ ИЗ ФИНИКОВ» (номер + суть заглавными).
- "keywords": 6–10 основ важных слов из tts в нижнем регистре (подсветка субтитров).
- "inserts": 3–4 карточки поверх видео, как в шортсах. Поля "at" и "until" — ОДНО обычное русское слово из tts этого куска, с которого карточка
  начинается и перед которым кончается ("until" позже "at", слово реально есть в тексте, не имя и не число). Виды:
   {{"kind": "step", "args": {{"n": 1, "title": "суть 2-4 слова", "sub": "до 30 знаков"}}, "sfx": "whoosh"}}
   {{"kind": "counter", "args": {{"n": "число как в жизни: «32 млн»", "title": "1-3 слова", "note": "до 14 знаков", "curve": "up"}}, "sfx": "success"}}
   {{"kind": "versus", "args": {{"a_title": "обычно 2-6 слов", "a_n": "цифра", "b_title": "у них 2-6 слов", "b_n": "цифра", "title": "до 5 слов"}}, "sfx": "impact"}}
   {{"kind": "title", "args": {{"t": "2-4 слова", "sub": "до 60 знаков", "pill": "1-2 слова"}}, "sfx": "reels_transition"}}
   {{"kind": "list", "args": {{"title": "2-3 слова", "items": [["что", "ответ"], ...до 4]}}, "sfx": "notification"}}
  Цифры в карточках — только те, что звучат в тексте.
- "fx": 0–2 эффекта [{{"kind": "money|mind|fire|spark|hearts|check|wow", "at": "слово из tts"}}] — только по смыслу.

И на весь ролик:
- "title": заголовок YouTube до 70 знаков — сильный, с цифрой/интригой, без кликбейта-обмана (пример построения: «10 роликов, которые взорвали интернет — разбираю, почему»; придумай своё).
- "description": 3–5 строк описания: что внутри, кому полезно. Без ссылок и таймкодов (их добавлю сам).
- "tags": 10–15 тегов через запятую.
- "thumb": текст на обложку — 2–4 слова КРУПНО (например «ПОЧЕМУ ЗАЛЕТЕЛО?»), и "thumb_sub" — до 3 слов.

Верни ТОЛЬКО JSON:
{{"title": "...", "description": "...", "tags": "...", "thumb": "...", "thumb_sub": "...",
 "parts": [{{"id": "<id ролика из списка>", "num": 10, "name": "суть 2-5 слов для оглавления", "hook": "...", "tts": "...", "keywords": [], "inserts": [], "fx": []}}, ... ровно 10, от №10 к №1]}}

РОЛИКИ (id · автор · длина исходника · о чём · наш короткий разбор):
{items}
"""


EN_PROMPT = """You write long-form YouTube videos (9–11 min) for "Host AI" — an AMERICAN channel. Host is an AI-generated digital avatar, speaks warm,
confident, casual American English, first person, with humor. Audience: people who want to grow their own channel / become creators.
Below is the RUSSIAN script of the same video: a countdown of 10 viral videos (#10 → #1), each part = 4 s of the original clip, then Host's breakdown.
ADAPT it for Americans (not word-for-word): native US phrasing, punchy short sentences, same facts only (do not invent facts or numbers),
same order and same "id" for every part. Keep the structure: intro hook inside part #10, open-loop bridge at the end of each part to the next one,
a "subscribe" line in parts #6 and #3 (different wording), and part #1 ends with 3 key rules + "subscribe for a new breakdown every week".
NO Russian, NO Telegram, NO "link in bio".
LENGTH: 1500–1700 English words total. Parts with short source clips (< 15 s): 90–110 words; others 150–175; #10 and #1: up to 200.
"tts": for voice-over — no emojis, no markdown.
Per part: "name" (2-5 words, English, for chapters), "hook" (up to 26 chars, like "#7 · 13 GRAMS"), "tts", "keywords" (6–10 lowercase
English word stems from tts), "inserts" (keep the same cards with English args; "at" and "until" = ONE plain English word that occurs in that
part's tts — not a name or number, "until" later than "at"; drop a card if you can't place it), "fx" (same, "at" = word from tts).
Whole video: "title" (up to 70 chars, strong curiosity, honest), "description" (3–5 lines, no links/timestamps), "tags" (10–15, comma separated),
"thumb" (2–4 words BIG, e.g. "WHY IT WENT VIRAL"), "thumb_sub" (up to 3 words).
Return ONLY JSON: {{"title": "...", "description": "...", "tags": "...", "thumb": "...", "thumb_sub": "...",
 "parts": [{{"id": "...", "num": 10, "name": "...", "hook": "...", "tts": "...", "keywords": [], "inserts": [], "fx": []}}, ... 10 parts]}}

RUSSIAN SCRIPT:
{ru}
"""


def write_script(src):
    s = J('script.json')
    if s:
        return s
    if EN:
        ru = json.load(open(os.path.join(HERE, 'work', f'L{N}', 'script.json'), encoding='utf-8'))
    items = '\n'.join(f"- id {x['id']} · {x['author']} · {x['src_dur']} с · {x['topic']}\n  наш разбор: {x['old_tts']}" for x in src)
    import write_plan
    for attempt in range(3):
        s = json_from(claude(EN_PROMPT.format(ru=json.dumps(ru, ensure_ascii=False)) if EN else PROMPT.format(items=items), WORK, timeout=1500))
        ids = {x['id'] for x in src}
        parts = s.get('parts', [])
        if len(parts) != 10 or {p['id'] for p in parts} != ids:
            log(f'L{N}: сценарий — не 10 разных роликов, ещё раз'); continue
        for p in parts:                          # карточки и эффекты — только на словах, которые есть в тексте (проверка шортсов)
            ws = [write_plan.norm(w) for w in p['tts'].split()]
            def pos(w, start=0):
                w = write_plan.norm(w or '')
                return next((i for i in range(start, len(ws)) if w and ws[i] == w), None)
            ins = []
            for it in p.get('inserts', []):
                a = pos(it.get('at'))
                b = pos(it.get('until'), (a or 0) + 1) if it.get('until') else None
                if a is None or (it.get('until') and b is None) or it.get('kind') not in ('title', 'list', 'num', 'counter', 'versus', 'dots', 'step', 'trend'):
                    log('карточка выброшена:', it.get('at'), it.get('until')); continue
                ins.append(it)
            p['inserts'] = ins
            p['fx'] = [f for f in p.get('fx', []) if pos(f.get('at')) is not None]
        words = sum(len(p['tts'].split()) for p in parts)
        log(f'L{N}: сценарий {words} слов')
        if words < (1400 if EN else 1250):
            log(f'L{N}: коротко ({words} слов) — ещё раз'); continue
        return J('script.json', s)
    raise RuntimeError('сценарий длинного не вышел')


def lock():
    f = open(os.path.join(HERE, 'pilot.lock'), 'w')
    for _ in range(180):                         # автопилот (RU/EN) сейчас работает с тем же Chrome — ждём до 3 ч
        try:
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1); return f
        except OSError:
            time.sleep(60)
    raise RuntimeError('автопилот не отпускает Chrome 3 ч')


def unlock(f):
    try:
        msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
    except OSError:
        pass
    f.close()


def render(s):
    import hg_make
    tpl = CFG['templates_en' if EN else 'templates'][0]['url']   # EN — своя копия шаблона: голос «2» по-английски, акцент US
    who = f'{HOST_EN} EN' if EN else HOST
    for p in s['parts']:
        raw = os.path.join(HERE, 'in', f"{TAG}s{p['num']}.mp4")
        if os.path.exists(raw) and os.path.getsize(raw) > 500_000:
            continue
        lk = lock()
        try:
            log(f"{TAG}: HeyGen №{p['num']} ({len(p['tts'].split())} слов)")
            try:
                hg_make.make(tpl, f"{who} {TAG}s{p['num']} — {p['name'][:40]}", p['tts'], raw, LOOK)
            except hg_make.NoLogin:
                if not hg_make.relogin():
                    raise
                hg_make.make(tpl, f"{who} {TAG}s{p['num']} — {p['name'][:40]}", p['tts'], raw, LOOK)
        finally:
            unlock(lk)


def cut(s, src):
    import edit
    by = {x['id']: x for x in src}
    for k, p in enumerate(s['parts']):
        out = os.path.join(HERE, 'out', f"{TAG}s{p['num']}.mp4")
        if os.path.exists(out) and os.path.exists(os.path.splitext(out)[0] + '.exp.json'):
            continue
        x = by[p['id']]
        last = p['num'] == 1
        ep = {'video': os.path.relpath(os.path.join(HERE, 'in', f"{TAG}s{p['num']}.mp4"), HERE), 'out': f"out/{TAG}s{p['num']}.mp4",
              'speed': 0.95 if EN else 1.1,    # EN чуть медленнее: шаблон HeyGen EN говорит быстро, иначе < 9 мин                    # длинный: медленнее шортса (1.23) — спокойнее слушать и ≥ 9 мин
              'react': {'src': x['src'], 'src_start': x['src_start'], 'lead': 4.0, 'bg_volume': 0.08, 'credit': f"{'Video' if EN else 'Видео'}: {x['author']} / YouTube",
                        'layout': 'pip', 'pip_d': 330, 'pip_y': 1480, 'bob': 14, 'ring': '#FFD800', 'pip_simple': True},
              'script': p['tts'], 'hook': {'text': p['hook'], 'dur': 3.0, 'sub': ''}, 'hook_look': 'marker',
              'cta_badge': ({'text': 'SUBSCRIBE', 'site': 'new breakdown every week'} if EN else {'text': 'ССЫЛКА В ОПИСАНИИ', 'site': TG_LINK}) if last else None,
              **({'lang': 'en'} if EN else {}),
              'fx': p.get('fx', []), 'sub_style': 'box', 'card_theme': None,
              'fix': {}, 'keywords': p.get('keywords', []), 'sounds': [],
              'inserts': [i for i in p.get('inserts', []) if i.get('kind') not in ('step', 'list')],   # 17.11: правило владельца — без «№1 №2 №3» и стопок-списков (и в длинных)
              'exp': {'long': N, 'num': p['num'], 'src': x['url']}}
        pp = os.path.join(WORK, f"s{p['num']}.json")
        json.dump(ep, open(pp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        log(f"{TAG}: монтаж №{p['num']}")
        edit.main(pp)
        os.chdir(HERE)


def side_png(p, path):
    """Боковые надписи кадра 16:9: слева номер и тема, справа подпись блога"""
    from PIL import Image, ImageDraw, ImageFont
    im = Image.new('RGBA', (1920, 1080), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    big = ImageFont.truetype(os.path.join(FONT, 'RussoOne-normal.ttf'), 210)
    mid = ImageFont.truetype(os.path.join(FONT, 'RussoOne-normal.ttf'), 54)
    sm = ImageFont.truetype(os.path.join(FONT, 'Montserrat-normal.ttf'), 34)
    L = 656                                       # ширина боковой полосы ((1920-608)/2)
    def center(text, font, y, fill, x0=0, w=L):
        tw = d.textlength(text, font=font)
        d.text((x0 + (w - tw) / 2, y), text, font=font, fill=fill, stroke_width=4, stroke_fill=(0, 0, 0, 200))
    center(f"{'#' if EN else '№'}{p['num']}", big, 260, (255, 216, 0, 255))
    words, lines, cur = p['name'].upper().split(), [], ''
    for w in words:                               # перенос по ширине полосы
        if d.textlength((cur + ' ' + w).strip(), font=mid) > L - 80 and cur:
            lines.append(cur); cur = w
        else:
            cur = (cur + ' ' + w).strip()
    lines.append(cur)
    for k, ln in enumerate(lines[:3]):
        center(ln, mid, 540 + k * 70, (255, 255, 255, 255))
    x0 = 1920 - L
    center((HOST_EN if EN else HOST).upper(), mid, 420, (255, 255, 255, 255), x0)
    center('why videos' if EN else 'разбираю, почему', sm, 500, (230, 230, 230, 255), x0)
    center('go viral' if EN else 'ролики залетают', sm, 545, (230, 230, 230, 255), x0)
    center(f"{11 - p['num']} / 10", sm, 640, (255, 216, 0, 255), x0)
    im.save(path)


def compose(s):
    parts = []
    for p in s['parts']:
        v = os.path.join(HERE, 'out', f"{TAG}s{p['num']}.mp4")
        h = os.path.join(WORK, f"h{p['num']}.mp4")
        if not os.path.exists(h):
            png = os.path.join(WORK, f"side{p['num']}.png"); side_png(p, png)
            fc = ("[0:v]split[a][b];[a]scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,boxblur=40,eq=brightness=-0.38:saturation=0.8[bg];"
                  "[b]scale=-2:1080[fg];[bg][fg]overlay=(W-w)/2:0[v1];[v1][1:v]overlay=0:0,fps=30,format=yuv420p[v]")
            subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', v, '-loop', '1', '-i', png, '-filter_complex', fc, '-map', '[v]', '-map', '0:a',
                            '-shortest', '-c:v', 'libx264', '-preset', 'medium', '-crf', '22', '-maxrate', '5M', '-bufsize', '10M',
                            '-c:a', 'aac', '-b:a', '160k', '-ar', '48000', '-ac', '2', h], check=True)
        parts.append((p, h, dur(h)))
    lst = os.path.join(WORK, 'concat.txt')
    open(lst, 'w', encoding='utf-8').write(''.join(f"file '{h.replace(os.sep, '/')}'\n" for _, h, _ in parts))
    subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 'concat', '-safe', '0', '-i', lst, '-c', 'copy', '-movflags', '+faststart', OUT], check=True)
    t, ch = 0.0, []
    for p, h, d in parts:
        ch.append(f"{int(t // 60)}:{int(t % 60):02d} {'#' if EN else '№'}{p['num']} — {p['name']}")
        t += d
    log(f'{TAG}: готово {OUT} — {t / 60:.1f} мин')
    return ch, t


def thumb(s, src):
    """Обложка 1280x720: кадр самого сильного ролика (№1) + крупный текст"""
    from PIL import Image, ImageDraw, ImageFont, ImageFilter
    p1 = next(p for p in s['parts'] if p['num'] == 1)
    x = next(x for x in src if x['id'] == p1['id'])
    fr = os.path.join(WORK, 'thumb_src.jpg')
    subprocess.run(['ffmpeg', '-y', '-v', 'error', '-ss', str(float(x['src_start']) + 1.5), '-i', os.path.join(HERE, x['src']), '-frames:v', '1', fr], check=True)
    im = Image.open(fr).convert('RGB')
    bg = im.resize((1280, int(im.height * 1280 / im.width))).crop((0, 0, 1280, 720)).filter(ImageFilter.GaussianBlur(18))
    fg = im.resize((int(im.width * 720 / im.height), 720))
    canvas = bg.copy(); canvas.paste(fg, (1280 - fg.width - 40, 0))
    d = ImageDraw.Draw(canvas)
    f1 = ImageFont.truetype(os.path.join(FONT, 'RussoOne-normal.ttf'), 104)
    f2 = ImageFont.truetype(os.path.join(FONT, 'RussoOne-normal.ttf'), 60)
    y = 150
    for ln in re.sub(r'\s+', ' ', s.get('thumb', 'ПОЧЕМУ ЗАЛЕТЕЛО?')).upper().split(' ', 1):
        d.text((50, y), ln, font=f1, fill=(255, 216, 0), stroke_width=8, stroke_fill=(0, 0, 0)); y += 125
    d.text((50, y + 20), (s.get('thumb_sub') or '10 РАЗБОРОВ').upper(), font=f2, fill=(255, 255, 255), stroke_width=6, stroke_fill=(0, 0, 0))
    out = os.path.join(HERE, 'out', f'{TAG}_thumb.jpg'); canvas.save(out, quality=92)
    return out


def set_local_file(pg, path):
    """input[type=file] ← локальный путь через CDP DOM.setFileInputFiles (Хром на этом же ПК), без лимита 50 МБ"""
    cdp = pg.context.new_cdp_session(pg)
    r = cdp.send('Runtime.evaluate', {'expression': """(() => { const walk = (root) => { const e = root.querySelector('input[type=file]'); if (e) return e;
        for (const n of root.querySelectorAll('*')) if (n.shadowRoot) { const f = walk(n.shadowRoot); if (f) return f; } return null; }; return walk(document); })()"""})
    oid = r['result'].get('objectId')
    if not oid:
        raise RuntimeError('не нашёл input[type=file] для загрузки')
    cdp.send('DOM.setFileInputFiles', {'files': [os.path.abspath(path)], 'objectId': oid})
    cdp.detach()


def upload(s, src, chapters):
    """YouTube Студия: доступ по ссылке (не отложка — владелец сначала смотрит), отметка ИИ, обложка если канал разрешает"""
    from playwright.sync_api import sync_playwright
    from pilot_common import social_ctx
    import pub_yt
    tg = TG_URL
    if EN:
        desc = (f"{s['description']}\n\nChapters:\n" + '\n'.join(chapters)
                + '\n\nOriginal videos (all rights belong to their creators; this is commentary and analysis):\n'
                + '\n'.join(f"• {x['author']}: {x['url']}" for x in src))
    else:
        desc = (f"👉 Полные разборы и приёмы — в моём телеграме: {tg}\n\n{s['description']}\n\nТаймкоды:\n" + '\n'.join(chapters)
                + '\n\nОригиналы роликов (все права — у авторов, здесь — разбор и комментарий):\n'
                + '\n'.join(f"• {x['author']}: {x['url']}" for x in src))
    desc = desc.replace('<', '').replace('>', '')[:4900]
    with sync_playwright() as p:
        if EN:                                   # US-канал — свой Chrome :9336 (как en_pilot)
            from pilot_common import connect_cdp
            import en_pilot
            pg = connect_cdp(p, en_pilot.PORT, en_pilot.PROFILE).contexts[0].new_page()
        else:
            pg = social_ctx(p).new_page()
        try:
            pg.goto(f'https://studio.youtube.com/channel/{pub_yt.CH_EN if EN else pub_yt.CH}/videos/upload?d=ud', timeout=60000)
            pg.wait_for_selector('input[type=file]', state='attached', timeout=40000)
            set_local_file(pg, OUT)   # 11.11: >50 МБ через CDP-коннект Playwright не передаёт — даём Хрому путь на диске
            pg.wait_for_selector('#title-textarea #textbox', timeout=120000); time.sleep(3)
            pg.locator('#title-textarea #textbox').click(); pg.keyboard.press('Control+A'); pg.keyboard.type(s['title'][:100])
            pg.locator('#description-textarea #textbox').click(); pg.keyboard.press('Control+A'); pg.keyboard.press('Delete')
            pg.keyboard.insert_text(desc)
            try:
                th = pg.locator('input#file-loader')
                if th.count():
                    th.first.set_input_files(J.thumb_path); time.sleep(5); log(f'{TAG}: обложка поставлена')
            except Exception as e:
                log(f'{TAG}: обложку не поставил —', str(e)[:100])
            pg.locator('tp-yt-paper-radio-button[name="VIDEO_MADE_FOR_KIDS_NOT_MFK"]').click()
            try:
                pg.locator('#toggle-button').first.click(); time.sleep(1.5)
                pg.locator('tp-yt-paper-radio-button[name="VIDEO_HAS_ALTERED_CONTENT_YES"]').first.click(timeout=5000)
                tags = pg.locator('#tags-container input, ytcp-free-text-chip-bar input').first
                if tags.count():
                    tags.click(); pg.keyboard.insert_text(s.get('tags', '')[:450] + ','); time.sleep(1)
            except Exception as e:
                log('  YT: ИИ/теги —', str(e)[:80])
            url = None
            for _ in range(30):              # 11.11: ссылку берём из video-id диалога (a[href*=youtu] ловил справку creatoracademy)
                vid = pg.locator('ytcp-uploads-dialog[video-id]').first.get_attribute('video-id') if pg.locator('ytcp-uploads-dialog[video-id]').count() else None
                if vid:
                    url = f'https://youtu.be/{vid}'; break
                time.sleep(2)
            for _ in range(3):
                pg.locator('#next-button').click(); time.sleep(2)
            pg.locator('tp-yt-paper-radio-button[name="UNLISTED"]').first.click(); time.sleep(1)
            btn = pg.locator('#done-button')
            for _ in range(900):                 # длинный файл: ждём, пока загрузится
                if btn.get_attribute('aria-disabled') != 'true': break
                time.sleep(2)
            # 17.11: «Готово» активна ещё ДО конца загрузки; закрыли вкладку → «Upload interrupted / Processing abandoned»
            # (так пропали L1en и первые L2en/L3en). Ждём, пока в окне не исчезнет «Загрузка N%» / «Uploading N%»
            prog = pg.locator('ytcp-uploads-dialog .progress-label, ytcp-uploads-dialog ytcp-video-upload-progress').first
            for k in range(1200):
                t = (prog.inner_text() if prog.count() else '') or ''
                if t and not re.search(r'(Uploading|Загрузка|Загружено)\D*\d+\s*%', t, re.I):
                    log(f'{TAG}: загрузка файла закончена — {t.strip()[:60]}'); break
                if k % 30 == 0: log(f'{TAG}: заливаю файл — {t.strip()[:60]}')
                time.sleep(3)
            btn.click(); time.sleep(5)
            for _ in range(30):
                close = pg.locator('ytcp-video-share-dialog #close-button, ytcp-uploads-still-processing-dialog #close-button')
                if close.count() and close.first.is_visible():
                    close.first.click(); time.sleep(2)
                ok = pg.get_by_role('button', name=re.compile(r'^\s*(OK|ОК|Got it)\s*$'))
                for i in range(ok.count()):
                    try:
                        if ok.nth(i).is_visible(): ok.nth(i).click(timeout=3000); time.sleep(2); break
                    except Exception: pass
                if not pg.locator('ytcp-uploads-dialog #done-button').is_visible():
                    break
                time.sleep(2)
            return url
        finally:
            try: pg.close()
            except Exception: pass


def main():
    src = sources()
    s = write_script(src)
    if '--script-only' in sys.argv:
        return
    render(s)
    if '--render-only' in sys.argv:              # 25.11: сначала тратим кредиты HeyGen, монтаж потом
        return
    cut(s, src)
    ch, t = compose(s)
    J.thumb_path = thumb(s, src)
    st = J('result.json') or {}
    if '--no-upload' not in sys.argv and not st.get('url'):
        lk = lock()
        try:
            url = upload(s, src, ch)
        finally:
            unlock(lk)
        st = J('result.json', {'url': url, 'title': s['title'], 'minutes': round(t / 60, 1), 'chapters': ch})
    log(f'{TAG}: итог', json.dumps(st, ensure_ascii=False))
    print(json.dumps(st, ensure_ascii=False))


if __name__ == '__main__':
    main()
