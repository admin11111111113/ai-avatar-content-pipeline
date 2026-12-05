# Воронка в цифрах: подписчики и просмотры Host и VideoRils (каждые 3 ч из pilot.py) + раз в день разбор от Claude:
# оценка, что заходит, что нет, и что сделать завтра. Окно программы читает stats.json и analysis.json.
import json, os, re, subprocess, time, urllib.request
import datetime as dt
from pilot_common import CFG, HERE, MSK, log, load, claude, json_from, heygen_ctx, social_ctx
import retention
from config import TG_LINK, ids, path as cfg_path

STATS = os.path.join(HERE, 'stats.json')
ANALYSIS = os.path.join(HERE, 'analysis.json')
REPORTS = os.path.join(HERE, 'reports')
YT_NA, YT_VR, YT_EN = ids('yt_channel_ru'), ids('yt_channel_sister'), ids('yt_channel_en')
VR_DIR = cfg_path('sister_autopilot_dir')       # соседний автопилот (свой канал) — его состояние для общего разбора


def num(s):
    """«1,2 тыс.» / «3.4K» / «12 345» → число"""
    s = s.strip().lower().replace('\xa0', ' ')
    m = re.match(r'([\d\s]*\d(?:[.,]\d+)*)\s*(тыс|млн|k|m)?', s)
    if not m:
        return None
    d = m.group(1).replace(' ', '')
    if not m.group(2) and re.fullmatch(r'\d{1,3}([,.]\d{3})+', d):   # «4,052» в TikTok — это 4052 (запятая = разделитель тысяч), а не 4,052
        d = re.sub(r'[,.]', '', d)
    v = float(d.replace(',', '.'))
    return int(v * {'тыс': 1e3, 'k': 1e3, 'млн': 1e6, 'm': 1e6}.get(m.group(2), 1))


def _try(name, fn, *a):
    try:
        return fn(*a)
    except Exception as e:
        log(f'статистика {name}: не прочитал —', str(e)[:120])
        return None


UTF8_ENV = {**os.environ, 'PYTHONIOENCODING': 'utf-8', 'PYTHONUTF8': '1'}   # yt-dlp без консоли пишет в cp1251


def youtube(ch):
    out = subprocess.run(['yt-dlp', '--flat-playlist', '--print', '%(view_count)s\t%(id)s\t%(title)s', f'https://www.youtube.com/channel/{ch}/shorts'],
                         capture_output=True, text=True, encoding='utf-8', errors='replace', env=UTF8_ENV, timeout=180, creationflags=0x08000000).stdout
    vids = [{'views': int(v), 'id': i, 'title': t} for v, i, t in (ln.split('\t', 2) for ln in out.splitlines() if ln.count('\t') >= 2) if v.isdigit()]
    big = [v for v in vids if v['views'] >= 1000]   # список Shorts отдаёт «2,6 тыс.» → 2600; точное число — со страницы самого ролика
    if big:
        ex = subprocess.run(['yt-dlp', '--skip-download', '--print', '%(id)s\t%(view_count)s'] + [f'https://www.youtube.com/shorts/{v["id"]}' for v in big],
                            capture_output=True, text=True, encoding='utf-8', errors='replace', env=UTF8_ENV, timeout=300, creationflags=0x08000000).stdout
        exact = dict(ln.split('\t', 1) for ln in ex.splitlines() if '\t' in ln)
        for v in big:
            if (exact.get(v['id']) or '').strip().isdigit():
                v['views'] = int(exact[v['id']])
    subs = None
    for _ in range(3):                           # 05.12: публичный счётчик подписчиков yt-dlp отдаёт через раз (Host RU — 3 из 3 None) → до 3 попыток, дальше Студия/прошлая цифра
        info = subprocess.run(['yt-dlp', '-J', '--flat-playlist', '--playlist-items', '0', f'https://www.youtube.com/channel/{ch}'],
                              capture_output=True, text=True, encoding='utf-8', errors='replace', env=UTF8_ENV, timeout=120, creationflags=0x08000000).stdout
        try:
            subs = json.loads(info).get('channel_follower_count') if info.strip() else None
        except ValueError:
            subs = None
        if subs is not None:
            break
    if not vids and subs is None:
        raise RuntimeError('YouTube ничего не отдал')
    return {'subs': subs, 'views': sum(v['views'] for v in vids), 'count': len(vids), 'videos': vids}   # 15.11: все ролики, не 30 — иначе сумма врёт


def _text(ctx, url, wait=12, scroll=0):
    """Текст страницы; scroll>0 — список с подгрузкой: текст снимаем на каждом шаге и склеиваем"""
    pg = ctx.new_page()                          # своя вкладка — вкладки пользователя не трогаем
    try:
        pg.goto(url, timeout=60000); time.sleep(wait)
        parts = [pg.inner_text('body')]
        for _ in range(scroll):
            pg.mouse.move(700, 600); pg.mouse.wheel(0, 700); time.sleep(1.5)
            parts.append(pg.inner_text('body'))
        return '\n'.join(parts)
    finally:
        pg.close()


def tiktok(ctx):
    home = _text(ctx, 'https://www.tiktok.com/tiktokstudio')
    m = re.search(r'Подписчики\s*\n\s*([^\n]+)', home)
    w = re.search(r'Просмотры видео\s*\n\s*([^\n]+)', home)
    lines = [x.strip() for x in _text(ctx, 'https://www.tiktok.com/tiktokstudio/content', scroll=60).splitlines() if x.strip()]
    vids, seen = [], set()
    for i, ln in enumerate(lines):               # 00:35 / подпись / «30 окт, 17:00» / доступ / просмотры / лайки / комментарии
        if re.fullmatch(r'\d\d:\d\d', ln) and i + 6 < len(lines) and num(lines[i + 4]) is not None and (lines[i + 1], lines[i + 2]) not in seen:
            seen.add((lines[i + 1], lines[i + 2]))
            vids.append({'title': lines[i + 1][:90], 'date': lines[i + 2], 'views': num(lines[i + 4]),
                         'likes': num(lines[i + 5]), 'comments': num(lines[i + 6])})
    vids = [v for v in vids if not _tt_future(v['date'])]   # сверху списка — отложенные (0 просмотров): их не считаем, иначе все ролики «по нулям»
    return {'subs': num(m.group(1)) if m else None, 'views_7d': num(w.group(1)) if w else None,
            'views': sum(v['views'] or 0 for v in vids), 'count': len(vids), 'videos': vids[:40]}


_MON = {'янв': 1, 'фев': 2, 'мар': 3, 'апр': 4, 'мая': 5, 'май': 5, 'июн': 6, 'июл': 7, 'авг': 8, 'сен': 9, 'окт': 10, 'ноя': 11, 'дек': 12}


def _tt_future(d):
    """«13 нояб, 01:00 (GMT+N) City» — дата в будущем = отложенная публикация"""
    m = re.match(r'(\d{1,2})\s+([а-я]{3})[а-я.]*,?\s+(\d{1,2}):(\d\d)', d or '')
    if not m or m.group(2) not in _MON:
        return False
    now = dt.datetime.now()
    try:
        t = dt.datetime(now.year, _MON[m.group(2)], int(m.group(1)), int(m.group(3)), int(m.group(4)))
    except ValueError:
        return False
    if t - now > dt.timedelta(days=200): t = t.replace(year=now.year - 1)   # декабрь, смотрим в январе
    return t > now + dt.timedelta(hours=2)


def instagram(ctx):
    """15.11: ВСЕ рилсы (листаем сетку до конца, ключ — ссылка на рилс), а не 12 первых ячеек — сумма раньше врала в 17 раз"""
    pg = ctx.new_page()
    try:
        pg.goto(f"https://www.instagram.com/{ids('ig_handle')}/reels/", timeout=60000); time.sleep(10)
        t = pg.inner_text('body')
        m = re.search(r'([\d\s,.]+(?:\s*тыс\.?)?)\s*подписчик', t)
        js = """() => [...document.querySelectorAll('a[href*="/reel/"]')].map(a => [a.getAttribute('href'), a.innerText || ''])"""
        got, still = {}, 0
        for _ in range(80):
            n0 = len(got)
            for h, txt in pg.evaluate(js):
                v = next((num(x) for x in txt.splitlines() if re.fullmatch(r'\s*[\d\s,.]+(\s*(тыс|млн)\.?)?\s*', x) and x.strip()), None)
                if v is not None: got[h] = v
            still = still + 1 if len(got) == n0 else 0
            if still >= 4: break
            pg.mouse.move(700, 600); pg.mouse.wheel(0, 1200); time.sleep(1.5)
    finally:
        pg.close()
    if not got:
        raise RuntimeError('сетка рилсов пустая')
    vids = [{'id': h.rstrip('/').split('/')[-1], 'views': v} for h, v in got.items()]
    return {'subs': num(m.group(1)) if m else None, 'views': sum(v['views'] for v in vids), 'count': len(vids), 'videos': vids}


def _go(ctx, url, wait=12):
    """Текст тяжёлой страницы (VK/Facebook): не ждём полной загрузки, только DOM"""
    pg = ctx.new_page()
    try:
        pg.goto(url, timeout=60000, wait_until='domcontentloaded'); time.sleep(wait)
        return pg.inner_text('body')
    finally:
        pg.close()


def yt_studio(ctx, ch):
    """Канал скрывает число подписчиков от всех — берём из Студии (вход есть в Chrome VideoRils)"""
    t = _go(ctx, f'https://studio.youtube.com/channel/{ch}')
    m = re.search(r'Аналитика по каналу\s*\n\s*Подписчики\s*\n\s*([^\n]+)', t)
    w = re.search(r'Просмотры\t\s*([^\t\n]+)', t)
    pub = youtube(ch)
    return {'subs': num(m.group(1)) if m else None, 'views': pub['views'], 'views_28d': num(w.group(1)) if w else None, 'videos': pub['videos']}


def yt_studio_subs(ctx, ch):
    """05.12: точное число подписчиков из Студии (публичное yt-dlp врёт/пустое)"""
    t = _go(ctx, f'https://studio.youtube.com/channel/{ch}')
    m = re.search(r'Аналитика по каналу\s*\n\s*Подписчики\s*\n\s*([^\n]+)', t) or re.search(r'Channel analytics\s*\n\s*(?:Current )?[Ss]ubscribers\s*\n\s*([^\n]+)', t)
    return num(m.group(1)) if m else None


def yt_studio_views(ctx, ch, data):
    """15.11 (владелец: «точные цифры на панель»): публичный счётчик YouTube отстаёт на часы (2 против 9 в Студии).
    Берём просмотры Shorts из списка в Студии и подменяем ими публичные — по названию ролика."""
    if not data or not data.get('videos'):
        return data
    pg = ctx.new_page()
    try:
        pg.goto(f'https://studio.youtube.com/channel/{ch}/videos/short', timeout=60000); time.sleep(9)
        got = {}
        rows = pg.locator('ytcp-video-row')
        for i in range(min(rows.count(), 30)):
            r = rows.nth(i)
            try:
                t = r.locator('#video-title').first.inner_text().strip()
                v = r.locator('.tablecell-views').first.inner_text().strip()
            except Exception:
                continue
            n = num(v) if re.search(r'\d', v) else None
            if t and n is not None: got[t] = int(n)
    finally:
        pg.close()
    hit = 0
    for v in data['videos']:
        if v.get('title', '').strip() in got:
            v['views'] = got[v['title'].strip()]; hit += 1
    if hit:
        data['views'] = sum(v['views'] for v in data['videos']); data['exact'] = 'studio'   # videos = все ролики канала
    log(f'YouTube Студия: точные просмотры у {hit} из {len(data["videos"])} роликов')
    return data


def vk(ctx, club=ids('vk_club_sister'), tries=3):
    for n in range(tries):                       # страница клипов иногда не успевает прогрузиться — пробуем ещё
        try:
            return _vk(ctx, club, 12 + 8 * n)
        except RuntimeError:
            if n == tries - 1: raise


def _vk_text(ctx, url, wait):
    """15.11: ВК держит в странице только часть клипов (верхние выгружаются при прокрутке) — собираем просмотры
    по ссылке каждого клипа на каждом шаге прокрутки. Возвращает (текст страницы, {ссылка: просмотры})."""
    js = """() => [...document.querySelectorAll('a[href*="clip-"]')].map(a => [a.getAttribute('href'), a.innerText || ''])"""
    pg = ctx.new_page()
    try:
        pg.goto(url, timeout=60000, wait_until='domcontentloaded'); time.sleep(wait)
        t = pg.inner_text('body')
        got, still = {}, 0
        for _ in range(60):
            n0 = len(got)
            for h, txt in pg.evaluate(js):
                v = next((num(x) for x in txt.splitlines() if re.fullmatch(r'\s*[\d\s,.]+(K|M|тыс\.?)?\s*', x) and x.strip()), None)
                if v is not None: got[h.split('&')[0]] = v
            still = still + 1 if len(got) == n0 else 0
            if still >= 4: break
            pg.mouse.move(600, 600); pg.mouse.wheel(0, 1500); time.sleep(2)
        return t, got
    finally:
        pg.close()


def _vk(ctx, club, wait):
    t, got = _vk_text(ctx, f'https://vk.ru/clips/{club}', wait)
    lines = [x.strip() for x in t.splitlines()]
    i = lines.index('Отложенные') if 'Отложенные' in lines else -1
    j = lines.index('Мои клипы') if 'Мои клипы' in lines else -1
    if i >= 0 and j >= 0:
        nums = [num(x) for x in lines[i + 1:j] if re.fullmatch(r'[\d\s,.]+(K|M|тыс\.?)?', x)]
        views = nums[1:]                         # первое число — сколько в отложке
    else:                                        # отложки нет (новое сообщество): «Клипы N», дальше просмотры по клипам
        k = next((n for n, x in enumerate(lines) if re.fullmatch(r'Клипы \d+', x)), None)
        if k is None:
            raise RuntimeError('нет списка клипов')
        views = []
        for x in lines[k + 1:]:
            if not x: continue
            if not re.fullmatch(r'[\d\s,.]+(K|M|тыс\.?)?', x): break
            views.append(num(x))
        nums = [0] + views
    if got: views = list(got.values())           # 15.11: по ссылкам — все клипы, а не те, что сейчас в странице
    m = None                                     # в полной версии число скрыто; m.vk.com из некоторых сетей не открывается — m.vk.ru
    pg = ctx.new_page()
    try:                                         # грузится по-разному: ждём сам текст «N подписчиков», а не фикс. паузу
        pg.goto(f'https://m.vk.ru/{club}', timeout=60000, wait_until='domcontentloaded')
        pg.get_by_text(re.compile(r'\d\s*подписчик')).first.wait_for(timeout=30000)
        m = re.search(r'([\d\s,.]+(?:K|тыс\.?)?)\s*подписчик', pg.inner_text('body'))
    except Exception:
        pass
    finally:
        pg.close()
    m = m or re.search(r'Подписались ([\d\s]+) из', t)   # мало подписчиков: ВК пишет «Подписались 6 из 10»
    return {'subs': num(m.group(1)) if m else None, 'views': sum(v or 0 for v in views), 'count': len(views), 'scheduled': nums[0] if nums else None, 'videos': [{'views': v} for v in views]}


def facebook(ctx):
    a = _go(ctx, 'https://www.facebook.com/professional_dashboard/profile_insights/audience/')
    m = re.search(r'\n([\d\s,.]+(?:\s*тыс\.)?)\s*\nВсего подписчиков', a)
    v = _go(ctx, 'https://www.facebook.com/professional_dashboard/profile_insights/views/')
    w = re.search(r'Последние 28\s*дней[^\n]*\n\s*([\d\s,.]+(?:\s*тыс\.)?)\s*\n', v)
    vids = fb_videos(ctx)                        # «за 28 дней» — скользящее окно, «+» от него врёт; итог — сумма по роликам
    w = num(w.group(1)) if w else None
    fb_sane(vids, w)
    tot = sum(x['views'] for x in vids) if vids else None   # библиотека отдаёт только ~5 последних роликов — сумма занижена
    return {'subs': num(m.group(1)) if m else None, 'views': tot if tot is not None else w,   # 15.11: библиотека читается целиком — сумма по роликам
            'views_28d': w, 'count': len(vids), 'videos': vids}


def fb_sane(vids, w28=None):
    """24.11: один ролик прочитался как 59 000 000 (мусорная строка вместо просмотров) → итог 59 млн.
    Ролик с просмотрами больше 20× остальных вместе (и >50 000) — ошибка чтения, обнуляем."""
    # 27.11: мусор пришёл сразу у двух роликов (13 млн и 10 млн) — они «прикрывали» друг друга в сумме остальных.
    # Теперь сравниваем только с правдоподобными (≤50 000) роликами.
    normal = sum((o.get('views') or 0) for o in vids if (o.get('views') or 0) <= 50000)
    top = sorted(((o.get('views') or 0) for o in vids), reverse=True)
    second = top[1] if len(top) > 1 else 0
    for v in vids:
        x = v.get('views') or 0
        if x > 5000 and second and x > 30 * second and not (w28 and w28 >= 0.5 * x):   # 05.12: 65 000 при соседях ~400 и «за 28 дней» ~4к — мусор
            log(f'FB: отбросил подозрительные просмотры {x} у «{v["title"][:40]}» (следующий ролик {second})'); v['views'] = 0; continue
        if x > 50000 and x > 20 * max(normal, w28 or 0, 100):
            log(f'FB: отбросил нереальные просмотры {x} у «{v["title"][:40]}»'); v['views'] = 0


def fb_merge(new, old):
    """16.11: библиотека FB иногда отдаёт не все ролики (39 из 55) → сумма «падала» и замер выбрасывался.
    Ролики, которых в этот раз не видно, берём из прошлого замера (по подписи; просмотры не убывают)."""
    if not new or not new.get('videos') or not old or not old.get('videos'):
        return
    seen = {v['title'] for v in new['videos']}
    keep = [v for v in old['videos'] if v['title'] not in seen]
    for v in new['videos']:                      # одна подпись могла прочитаться с меньшим числом — берём большее
        o = next((x['views'] for x in old['videos'] if x['title'] == v['title']), None)
        nv = v.get('views') or 0
        if o and nv < o and not (nv and o > 1000 and o > 5 * nv):   # 05.12: мусор 65 000 у ролика с 253 залип на неделю — «берём большее» его держало; свежее в 5+ раз меньше = старое было ошибкой
            v['views'] = o
    new['videos'] += keep
    fb_sane(new['videos'], new.get('views_28d'))
    new['views'], new['count'] = sum(v['views'] or 0 for v in new['videos']), len(new['videos'])
    if keep: log(f'FB: в библиотеке не прочитались {len(keep)} роликов — взял их из прошлого замера')


def fb_videos(ctx):
    """Библиотека контента → «Опубликованные»: подпись / «Опубликовано •» / дата / просмотры / зрители / …"""
    pg = ctx.new_page()
    try:
        pg.goto('https://www.facebook.com/professional_dashboard/content/content_library/', timeout=60000, wait_until='domcontentloaded'); time.sleep(12)
        parts = [pg.inner_text('body')]
        for _ in range(60):                      # 15.11: листаем до конца библиотеки (было 4 шага → ~20 из 46 роликов)
            pg.mouse.move(800, 700); pg.mouse.wheel(0, 800); time.sleep(2)
            parts.append(pg.inner_text('body'))
            if len(parts) > 8 and len(set(parts[-5:])) == 1: break   # 16.11: 3 одинаковых шага = пауза подгрузки, а не конец (читал 39 из 55)
    finally:
        pg.close()
    vids, seen = [], set()
    for t in parts:
        lines = [x.strip() for x in t.splitlines() if x.strip()]
        for i, ln in enumerate(lines):
            if ln.startswith('Опубликовано') and 0 < i and i + 2 < len(lines) and num(lines[i + 2]) is not None and (lines[i - 1], lines[i + 1]) not in seen:
                seen.add((lines[i - 1], lines[i + 1]))
                if lines[i - 1] != 'Нет текста':     # «обновил фото профиля» и прочие посты без текста — не ролики
                    vids.append({'title': lines[i - 1][:90], 'date': lines[i + 1], 'views': num(lines[i + 2])})
    return vids


DZEN = ids('dzen_editor_url')


def dzen(ctx):
    """Дзен VideoRils: подписчики со студии, просмотры по публикациям («посмотрели» у роликов, «дочитывания» у статей)"""
    home = _go(ctx, DZEN, 12)
    m = re.search(r'([\d\s]+)\s*\n\s*подписчик', home)
    t = _go(ctx, DZEN + '/publications', 14)
    vids = []
    for blk in re.split(r'\n(?=\d+:\d\d\n)', t):     # карточка ролика начинается с длительности «0:26»
        v = re.search(r'([\d\s]+)\n\s*посмотрели', blk)
        if not v:
            continue
        lines = [x.strip() for x in blk.splitlines() if x.strip()]
        sh = re.search(r'([\d\s]+)\n\s*показов', blk)
        vids.append({'title': lines[1][:90] if len(lines) > 1 else '', 'views': num(v.group(1)), 'shows': num(sh.group(1)) if sh else None})
    if m is None and not vids:
        raise RuntimeError('студия Дзена не открылась (вход?)')
    return {'subs': num(m.group(1)) if m else None, 'views': sum(v['views'] or 0 for v in vids), 'videos': vids}


def en_ctx(p):
    from pilot_common import connect_cdp
    import winpos
    br = connect_cdp(p, CFG.get('en_cdp', 9336), CFG.get('en_profile', ''))   # зависший — перезапуск
    winpos.hide(br)
    return br.contexts[0]


def telegram():
    tok = open(os.path.join(HERE, cfg_path('tg_token_file', 'tg_token.txt')), encoding='utf-8').read().strip()
    for k in range(4):                     # 03.11 разовый SSL-таймаут дал «ТГ None» — повторяем
        try:
            r = json.load(urllib.request.urlopen(f'https://api.telegram.org/bot{tok}/getChatMemberCount?chat_id={CFG["tg_channel"]}', timeout=45))
            return {'subs': r['result']}
        except Exception:
            if k == 3: raise
            time.sleep(15)


def chatplace(ctx):
    t = _text(ctx, 'https://app.chatplace.io/automations/')
    m = re.search(r'«ХОЧУ»[^\n]*\n(?:[^\n]*\n){0,6}?\s*Контакты\s*\n(?:\s*\n)*\s*(\d+)\s*\n(?:\s*\n)*\s*Конверсия\s*\n(?:\s*\n)*\s*(\d+)%', t)   # между названием и цифрами — «Включена», «Быстрая автоматизация»
    if not m:
        raise RuntimeError('нет блока «ХОЧУ» на странице')
    return {'contacts': int(m.group(1)), 'conv': int(m.group(2))}


def collect():
    from playwright.sync_api import sync_playwright
    snap = {'at': dt.datetime.now().isoformat(timespec='minutes'), 'ver': 2, 'na': {}, 'vr': {}}   # ver 2 (15.11): полные суммы по всем роликам
    snap['na']['youtube'] = _try('YouTube Host', youtube, YT_NA)
    snap['vr']['youtube'] = _try('YouTube VideoRils', youtube, YT_VR)
    snap['na']['telegram'] = _try('Телеграм', telegram)
    snap['na']['youtube_en'] = _try('YouTube EN', youtube, YT_EN)      # английский Host — в той же табличке, строки «EN»
    with sync_playwright() as p:
        ctx = _try('Chrome Host', social_ctx, p)
        if ctx:
            snap['na']['tiktok'] = _try('TikTok Host', tiktok, ctx)
            snap['na']['instagram'] = _try('Instagram', instagram, ctx)
            snap['na']['chatplace'] = _try('ChatPlace', chatplace, ctx)
            snap['na']['youtube'] = _try('YouTube Студия Host', yt_studio_views, ctx, YT_NA, snap['na'].get('youtube')) or snap['na'].get('youtube')
            s = _try('подписчики Студия Host', yt_studio_subs, ctx, YT_NA)
            if s is not None and isinstance(snap['na'].get('youtube'), dict):
                snap['na']['youtube']['subs'] = int(s)
            _try('удержание Host', retention.measure, ctx, 'na', (snap['na'].get('youtube') or {}).get('videos'))   # Студия YouTube Host — на этом же входе
        ctx = _try('Chrome VideoRils', heygen_ctx, p)
        if ctx:
            snap['vr']['tiktok'] = _try('TikTok VideoRils', tiktok, ctx)
            snap['vr']['youtube'] = _try('YouTube Студия VideoRils', yt_studio, ctx, YT_VR) or snap['vr']['youtube']
            # 05.12 владелец: VK Клипы VideoRils больше не ведём — не замеряем
            # ВК Host удалён 2026-11-03 (владелец) — не замеряем
            snap['vr']['facebook'] = _try('Facebook VideoRils', facebook, ctx)
            # Дзен исключён с 31.10 — не открываем
            _try('удержание VideoRils', retention.measure, ctx, 'vr', (snap['vr'].get('youtube') or {}).get('videos'))
        ctx = _try('Chrome Host EN', en_ctx, p)
        if ctx:
            snap['na']['facebook_en'] = _try('Facebook EN', facebook, ctx)   # Страница EN-канала (браузер от её имени)
            s = _try('подписчики Студия EN', yt_studio_subs, ctx, YT_EN)
            if s is not None and isinstance(snap['na'].get('youtube_en'), dict):
                snap['na']['youtube_en']['subs'] = int(s)
    _try('удержание в замер', retention.attach, snap)
    db = _load(STATS, {'days': {}})
    for pr, pl in (('na', 'facebook_en'), ('vr', 'facebook')):
        _try(f'FB склейка {pl}', fb_merge, snap[pr].get(pl), (db.get('last') or {}).get(pr, {}).get(pl))
    guard(db, snap)
    day = snap['at'][:10]
    db['days'].setdefault(day, snap)             # первый замер дня — база для «+N за сутки»
    db['days'][day + '_last'] = snap
    db['last'] = snap
    hist = db.setdefault('hist', [])             # 15.11: короткая история сумм — для «+ за сутки» на панели
    hist.append({'at': snap['at'], 'ver': 2, **{pr: {pl: {'views': d.get('views'), 'subs': d.get('subs')} for pl, d in snap[pr].items() if isinstance(d, dict)} for pr in ('na', 'vr')}})
    db['hist'] = hist[-300:]
    json.dump(db, open(STATS, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    log('статистика ✓', summary(snap))
    return db



def guard(db, snap):
    """15.11 (владелец: «видеть без ошибок количество просмотров, раз и навсегда»): просмотры не убывают.
    Замер меньше прошлого — страница недогрузилась (ВК 5225→21, Инста 27к→1.6к): оставляем прошлую верную цифру
    с пометкой stale. Настоящее падение (удалили ролики) принимаем, когда два замера подряд показали одно и то же."""
    last = db.get('last') or {}
    if last.get('ver') != 2:
        return
    pend = db.setdefault('pending_low', {})
    for pr in ('na', 'vr'):
        for pl, p in list((last.get(pr) or {}).items()):
            if not isinstance(p, dict) or not isinstance(p.get('views'), int) or p['views'] < 30:
                continue
            d, key, pv = snap[pr].get(pl), f'{pr}.{pl}', p['views']
            if not isinstance(d, dict) or not isinstance(d.get('views'), int):
                snap[pr][pl] = {**p, 'stale': p.get('stale') or last['at']}
                log(f'статистика {key}: не прочитал — на панели прошлая цифра {pv}')
                continue
            if d.get('subs') is None and p.get('subs') is not None:   # 05.12: подписчики не прочитались — показываем прошлую цифру, а не пусто
                d['subs'] = p['subs']; d['subs_stale'] = p.get('subs_stale') or last['at']
            v = d['views']
            if v < pv * 0.97 and v < pv - 20:
                q = pend.get(key)
                if isinstance(q, int) and abs(q - v) <= max(20, 0.03 * v):
                    pend.pop(key); log(f'статистика {key}: {v} < {pv} второй раз подряд — принимаю (ролики удалены)')
                else:
                    pend[key] = v
                    snap[pr][pl] = {**d, 'views': pv, 'videos': p.get('videos') or d.get('videos'), 'stale': p.get('stale') or last['at'], 'read': v}
                    log(f'статистика {key}: прочитал {v}, было {pv} — недогрузилось, оставляю {pv}')
            else:
                pend.pop(key, None)


def summary(s):
    na, vr = s.get('na', {}), s.get('vr', {})
    g = lambda d, k: (d or {}).get(k)
    return (f"Host: IG {g(na.get('instagram'), 'subs')} · TT {g(na.get('tiktok'), 'subs')} · YT {g(na.get('youtube'), 'subs')} · ТГ {g(na.get('telegram'), 'subs')} · EN YT {g(na.get('youtube_en'), 'subs')} · EN FB {g(na.get('facebook_en'), 'subs')}"
            f" | VideoRils: YT {g(vr.get('youtube'), 'subs')} · TT {g(vr.get('tiktok'), 'subs')} · VK {g(vr.get('vk'), 'views')} просм. · FB {g(vr.get('facebook'), 'subs')}")


def _load(p, d):
    try:
        return json.load(open(p, encoding='utf-8'))
    except (OSError, ValueError):
        return d


def due(path, hours):
    return not os.path.exists(path) or time.time() - os.path.getmtime(path) > hours * 3600


def _key(s):
    return re.sub(r'\W+', '', (s or '').lower())[:30]


def per_video(db):
    """Таблица «ролик → просмотры по площадкам + чем он сделан (тема, источник, тон, образ, кружок, субтитры)».
    По ней разбор учится, ЧТО именно людям интересно. Ролики без пары в pilot_state — старые, до автопилота"""
    st = load()
    now = dt.datetime.fromisoformat(db['last']['at']).astimezone()   # время замера, а не «сейчас»: вышедшее после замера ещё без цифр
    na = db['last'].get('na', {})
    rows, by_id = [], {}
    for i in st['items']:
        e = i.get('exp') or {}
        try:
            ex = json.load(open(os.path.join(HERE, 'out', f"n{i['id']}.exp.json"), encoding='utf-8')); ex.update(e); e = ex
        except (OSError, ValueError):
            pass
        at = dt.datetime.fromisoformat(i['at'])
        r = {'id': i['id'], 'вышел': i['at'][:16], 'часов_в_сети': round((now - at).total_seconds() / 3600) if at <= now else 'ещё не вышел',
             'тема': i.get('topic', '')[:120], 'заголовок': i.get('yt_title', ''), 'источник': i.get('author'),
             'исходник_x': e.get('src_x'), 'пул': e.get('pool'), 'тон': e.get('tone'), 'крючок': e.get('hook'),
             'образ': e.get('look'), 'кружок': e.get('lay') or e.get('layout'), 'субтитры': e.get('sub_style'), 'тип_концовки': e.get('cta_type'), 'по_разбору': e.get('by_analysis'), 'призыв': e.get('cta'), 'просмотры': {}}
        rows.append(r); by_id[i['id']] = (r, i)
    old = []
    for pl, field in (('youtube', 'yt_title'), ('tiktok', 'caption')):
        for v in (na.get(pl) or {}).get('videos', []):
            hit = next((r for r, i in by_id.values() if _key(v.get('title')) and _key(v.get('title')) in {_key(i.get(f)) for f in (field, 'tt_caption') if i.get(f)}), None)   # TikTok — своя подпись
            if hit:
                hit['просмотры'][pl] = v.get('views')
                if v.get('ret'): hit.setdefault('удержание', {})[pl] = v['ret']
                if pl == 'tiktok':
                    hit['лайки_tt'], hit['комменты_tt'] = v.get('likes'), v.get('comments')
            elif pl == 'youtube' or v.get('views'):
                old.append({'площадка': pl, 'заголовок': v.get('title'), 'просмотры': v.get('views')})
    out = sorted((r for r in rows if r['часов_в_сети'] != 'ещё не вышел'), key=lambda r: r['вышел'], reverse=True)
    ig = [v['views'] for v in (na.get('instagram') or {}).get('videos', [])]
    in_ig = [r for r in out if by_id[r['id']][1].get('posted', {}).get('instagram') == 'ok']   # перезаливы не везде — в сетке Инсты только выложенные туда
    for r, v in zip(in_ig, ig):                     # в Инсте названий нет: сетка идёт от новых к старым
        r['просмотры']['instagram'] = v
    in_vk = [r for r in out if by_id[r['id']][1].get('posted', {}).get('vk') == 'ok']   # VK — тоже сетка без названий, от новых к старым
    for r, v in zip(in_vk, (na.get('vk') or {}).get('videos', [])):
        r['просмотры']['vk'] = v.get('views')
    for r in out:
        _speed(r)
    return out, old, ig[len(in_ig):]


def _speed(r):
    """Сумма и темп считаем кодом — модель в уме делит с ошибками, а сравнивать ролики разного возраста надо по темпу"""
    r['всего'] = sum(x or 0 for x in r['просмотры'].values())
    h = r['часов_в_сети']
    r['в_час'] = round(r['всего'] / h, 1) if isinstance(h, int) and h > 0 else None


def vr_per_video(db):
    """VideoRils: ролик автопилота → просмотры по площадкам + чем сделан (крючок, приём крючка, вид плашки, субтитры).
    Без этого разбор видел только названия и не мог сказать, какой крючок/стиль работает"""
    st = _load(os.path.join(VR_DIR, 'state.json'), {'items': []})
    vr = db['last'].get('vr', {})
    now = dt.datetime.fromisoformat(db['last']['at']).astimezone()
    out = []
    for i in st['items']:
        at = dt.datetime.fromisoformat(i['at'])
        if at > now:
            continue
        out.append({'id': i['id'], 'вышел': i['at'][:16], 'часов_в_сети': round((now - at).total_seconds() / 3600), 'тема': i.get('topic', '')[:100],
                    'крючок': i.get('hook'), 'приём_крючка': i.get('hook_move'), 'плашка_крючка': i.get('hook_look'), 'субтитры': i.get('sub'),
                    'сцен': len(i.get('scenes') or []) or None, 'просмотры': {}, '_i': i})
    out.sort(key=lambda r: r['вышел'], reverse=True)
    for pl in ('youtube', 'tiktok', 'facebook'):     # названия = тема ролика (+ подпись) — сверяем по началу
        for v in (vr.get(pl) or {}).get('videos', []):
            r = next((r for r in out if _key(r['тема']) and _key(v.get('title')).startswith(_key(r['тема'])[:25])), None)
            if r and pl not in r['просмотры']:
                r['просмотры'][pl] = v.get('views')
                if v.get('ret'): r.setdefault('удержание', {})[pl] = v['ret']
    in_vk = [r for r in out if r['_i'].get('posted', {}).get('vk') == 'ok']
    for r, v in zip(in_vk, (vr.get('vk') or {}).get('videos', [])):
        r['просмотры']['vk'] = v.get('views')
    for r in out:
        r.pop('_i'); _speed(r)
    return out


def en_per_video(db):
    """Английский Host (YouTube + Facebook): ролик → просмотры. Раньше в разбор не попадала вовсе"""
    st = _load(os.path.join(HERE, 'en_state.json'), {'items': []})
    na = db['last'].get('na', {})
    now = dt.datetime.fromisoformat(db['last']['at']).astimezone()
    out = []
    for i in st['items']:
        at = dt.datetime.fromisoformat(i['at'])
        if at > now:
            continue
        r = {'id': i['id'], 'вышел': i['at'][:16], 'часов_в_сети': round((now - at).total_seconds() / 3600),
             'тема': (i.get('topic') or '')[:100], 'заголовок': i.get('yt_title'), 'просмотры': {}}
        for pl, field in (('youtube_en', 'yt_title'), ('facebook_en', 'caption')):
            k = _key(i.get(field))[:25]
            v = next((v for v in (na.get(pl) or {}).get('videos', []) if k and _key(v.get('title')).startswith(k)), None)
            if v:
                r['просмотры'][pl.replace('_en', '')] = v.get('views')
        _speed(r); out.append(r)
    return sorted(out, key=lambda r: r['вышел'], reverse=True)


def trend(db, plats=('youtube', 'tiktok', 'instagram')):
    """14.11: сторож охвата Host. Медиана просмотров «взрослых» роликов (3–9-й в списке, свежие 2 пропускаем)
    в последнем замере против медианы тех же позиций 7–14 дней назад. drop — на сколько % упало."""
    import statistics
    snaps = sorted(k for k in db.get('days', {}) if k.endswith('_last'))
    if len(snaps) < 8: return {}
    def med(day, pl):
        v = [x.get('views') for x in (((db['days'][day].get('na') or {}).get(pl) or {}).get('videos') or [])[2:9] if isinstance(x.get('views'), (int, float))]
        return statistics.median(v) if len(v) >= 4 else None
    out = {}
    for pl in plats:
        cur = med(snaps[-1], pl)
        base = [m for m in (med(d, pl) for d in snaps[-15:-7]) if m is not None]
        if cur is None or not base: continue
        b = statistics.median(base)
        out[pl] = {'cur': round(cur), 'base': round(b), 'drop': round(100 * (1 - cur / b)) if b else 0}
    return out


def trend_watch(db=None, limit=40):
    """Окно владельцу, если на площадке охват упал ≥limit% к прошлой неделе; по площадке не чаще раза в сутки"""
    from pilot_common import notify
    db = db or json.load(open(os.path.join(HERE, 'stats.json'), encoding='utf-8'))
    t = trend(db); path = os.path.join(HERE, 'trend_alert.json')
    seen = _load(path, {}); now = dt.datetime.now(); bad = []
    for pl, x in t.items():
        if x['drop'] >= limit and (not seen.get(pl) or now - dt.datetime.fromisoformat(seen[pl]) >= dt.timedelta(hours=24)):
            bad.append(f"{pl}: медиана {x['cur']} просм. против {x['base']} неделю назад (−{x['drop']}%)"); seen[pl] = now.isoformat()
    if bad:
        json.dump(seen, open(path, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        notify('Host: охват падает, надо разбираться:\n\n' + '\n'.join('• ' + b for b in bad))
    return t


def analyze(db):
    """Раз в день: Claude разбирает цифры ОТДЕЛЬНО по Host и VideoRils → оценка, что заходит/нет, что улучшить.
    Советы Host по сценариям (na.script_tips) автопилот сам подмешивает в write_plan — качество растёт без ручной работы"""
    st = load()
    vids, old, ig_old = per_video(db)
    na_items = [{'at': i['at'][:16], 'topic': i.get('topic', ''), 'source': i.get('author')} for i in st['items'][-30:] if i['at'] > dt.datetime.now(MSK).isoformat()]
    vr_st = _load(os.path.join(VR_DIR, 'state.json'), {'items': []})
    vr_rows, en_rows = vr_per_video(db), en_per_video(db)
    vr_plan = _load(os.path.join(VR_DIR, 'config.json'), {}).get('content_plan')   # контент-план по болям выключен 29.10 — тогда о болях не спрашиваем
    vr_pains = {x['id']: x['pain'] for x in _load(os.path.join(VR_DIR, 'content_plan.json'), {'pains': []})['pains']} if vr_plan else {}
    allowed = _allowed()
    prev = _load(ANALYSIS, {})                   # вчерашние советы — проверяем по цифрам, сработали ли
    prev_adv = {pr: {'date': prev.get('date'), 'actions': (prev.get(pr) or {}).get('actions', []), 'ideas': (prev.get(pr) or {}).get('ideas', [])} for pr in ('na', 'vr', 'en') if prev.get(pr)}
    days = sorted(k for k in db['days'] if not k.endswith('_last'))[-8:]
    hist = {d: summary(db['days'][d]) for d in days}
    last_short = {pr: {pl: {k: v for k, v in (x or {}).items() if k != 'videos'} for pl, x in d.items()} if isinstance(d, dict) else d for pr, d in db['last'].items()}
    prompt = f"""Ты — продюсер коротких видео, растишь ДВА РАЗНЫХ проекта, разбирай их отдельно. Сегодня {dt.date.today()}.
HOST («Host • AI channel»): ИИ-аватар реагирует на залетевшие ролики (разбор/реакция), 2 ролика в день (17:00 и 20:00 МСК) — YouTube Shorts, TikTok, Instagram Reels, VK Клипы;
  в 13:00 иногда «перезалив» хита (id с «r») ТОЛЬКО на площадку, где оригинал придушили — оценивай его как отдельную попытку на этой площадке.
  Цель — подписчики и переходы в Телеграм-канал {TG_LINK}. Аудитория — те, кто хочет стать блогером и зарабатывать (позже продадим им знания, как раскачать блог); сейчас только рост. Воронка: «ХОЧУ» в комментариях Instagram → бот ChatPlace → ссылка на ТГ (слово «ХОЧУ» стоит ТОЛЬКО в подписи Instagram).
  Ролик один на YouTube, TikTok и Instagram, поэтому в озвучке и на плашке призыв — «ссылка в шапке профиля»; НЕ советуй «ХОЧУ»/директ в озвучке или концовке.
  Решение владельца: темы — ЛЮБЫЕ залетевшие ролики (кроме политики/России/Украины), не только ИИ. Предлагай, как связать тему с ИИ и с ТГ, а не отказываться от тем.
VIDEORILS: канал приложения/сайта videorils.com, которое делает рилсы; 3 в день — YouTube, TikTok, VK Клипы, Facebook. Ролики — интересные факты, эффекты, уловки (НЕ про сам продукт — решение владельца), все собраны в VideoRils, в конце фраза «ролик собран в ВидеоРилс» + плашка videorils.com. Цель — просмотры и переходы на сайт.
  ВАЖНО: ролик в VK Клипах с ~4700 просмотрами ОПЛАЧЕН рекламой владельцем — это не органика, не считай его успехом и не делай по нему выводов.
HOST EN: английская версия (US-аудитория), 2 ролика в день — YouTube-канал и Facebook-страница; те же разборы, адаптированные на английский. Цель — подписчики.
УДЕРЖАНИЕ (поле «удержание» у ролика, где есть): youtube.stayed_pct — % зрителей ленты Shorts, которые НЕ пролистали ролик сразу (у залетающих Shorts обычно 70–90%; ниже ~50% — ролик режут первые 1–2 секунды: крючок/первый кадр/аватар);
  avg_s/len_s/avg_pct — средняя длительность просмотра и её доля от длины ролика (низкая при нормальном stayed_pct — провисает середина); tiktok.full_pct — % досмотревших до конца, tiktok.avg_s — среднее время; subs — подписки с ролика.
  ГЛАВНОЕ: по удержанию объясни, ГДЕ теряем зрителя (старт / середина / конец) и что поменять в первых секундах и длине. Это важнее выводов по темам. Ролики без поля — данных ещё нет.
У КАЖДОГО РОЛИКА уже посчитаны «всего» (сумма площадок) и «в_час» (темп = всего / часов в сети) — сравнивай ролики по «в_час», ролики < 24 ч в сети считай предварительными.
ТРЕНД ОХВАТА HOST по площадкам (медиана просмотров взрослых роликов сейчас против недели назад, drop = % падения): {json.dumps(trend(db), ensure_ascii=False)}
  Если где-то drop ≥ 30 — ПЕРВЫМ пунктом в na.fails назови площадку и вероятную причину (что поменялось в роликах/частоте/подписях с начала падения), первым в na.actions — что исправить. Цель — рост, падение нельзя пропускать.
Подписчики по дням: {json.dumps(hist, ensure_ascii=False)}
Последний замер (итоги по площадкам): {json.dumps(last_short, ensure_ascii=False)[:4000]}
VIDEORILS ПО КАЖДОМУ РОЛИКУ (тема, крючок-заголовок первых секунд, приём_крючка, плашка_крючка, стиль субтитров → просмотры; ищи, КАКОЙ приём крючка и стиль дают больше): {json.dumps(vr_rows, ensure_ascii=False)[:10000]}
HOST EN ПО КАЖДОМУ РОЛИКУ: {json.dumps(en_rows, ensure_ascii=False)[:3000]}
ДОПУСТИМЫЕ НАСТРОЙКИ для поля apply (бери значения ТОЛЬКО отсюда, буква в букву): {json.dumps(allowed, ensure_ascii=False)}
apply — это то, что автопилот САМ поставит в 2 из 3 следующих роликов (третий проверяет другие варианты). Ставь значение, только если цифры его поддерживают
(вариант был хотя бы в 2 роликах 24+ ч и его «в_час» заметно выше остальных) ИЛИ ты сознательно запускаешь проверку варианта, которого мало в данных (тогда так и напиши в actions). Иначе null.
ТВОИ ПРОШЛЫЕ СОВЕТЫ (проверь по цифрам, сработали ли, — в поле checked; несработавшее не повторяй): {json.dumps(prev_adv, ensure_ascii=False)[:3000]}
HOST ПО КАЖДОМУ РОЛИКУ (главное для разбора — учись на этих цифрах): {json.dumps(vids, ensure_ascii=False)[:9000]}
Старые ролики Host до автопилота (советы по Claude/нейросетям): {json.dumps(old, ensure_ascii=False)[:3000]}; Инстаграм, старые: {ig_old[:30]}
Ролики Host в отложке (ещё не вышли, не оценивай): {json.dumps(na_items, ensure_ascii=False)[:2500]}
Боли контент-плана VideoRils (id: название; пусто — план выключен, pains_more/pains_less оставь пустыми): {json.dumps(vr_pains, ensure_ascii=False)}
Ролики с датой в будущем ещё не вышли — их не оценивай по просмотрам.
КАК СУДИТЬ О ТЕМЕ: по СУММЕ просмотров ролика на всех площадках (с поправкой на часы в сети). Если на одной площадке ~5, а на другой сотни/тысячи — это сбой/придушка площадки, а НЕ провал темы.
topics_less — ТОЛЬКО корни тем роликов, провалившихся по сумме (нижние по сумме, 24+ ч в сети): автопилот такие темы больше не берёт совсем. topics_more — корни тем лучших по сумме: им приоритет.

ГЛАВНЫЙ ВОПРОС ПО HOST: что людям ИНТЕРЕСНО. Сравни ролики между собой по просмотрам (с поправкой на часы в сети и площадку):
какие темы и источники, какой тон, крючок, образ, кружок, субтитры, концовка дали больше; что провалилось. Мало данных — так и скажи и назови, что проверить дальше.
Будь честным и конкретным, с цифрами. Нельзя предлагать: политику, смену аватара (только «Аватар III»), смешивать Host и VideoRils, делать ролики VideoRils про сам продукт (пока не делаем).
Ответь ТОЛЬКО JSON:
{{"na": {{"score": "N/10", "main": "главное одной фразой до 90 знаков", "works": ["что заходит, с цифрами"], "fails": ["что не заходит, с цифрами"],
         "checked": ["прошлый совет → что показали цифры (сработал/нет/рано судить)"],
         "apply": {{"tone": null, "layout": null, "sub_style": null, "cta": null}},
         "retention": ["2-4 вывода по удержанию: где теряем зрителя (stayed_pct / avg_pct / full_pct с цифрами) и что конкретно поменять"],
         "actions": ["3-5 шагов, что улучшить"], "ideas": ["2-3 НОВЫЕ идеи попробовать: формат, фишка монтажа/субтитров, тренд, рубрика — чего у нас ещё нет"], "script_tips": ["3-5 коротких правил для автора сценариев: крючок, подача, призыв (по теме ролика). НЕ советуй в конце переходить на ИИ/промпты, если ролик не про ИИ — владелец запретил резкий скачок на промпты"],
         "interest": ["2-4 вывода: что именно интересно людям, по роликам с цифрами (тема → просмотры)"],
         "topics_more": ["5-12 ключевых слов/корней тем, которые брать ЧАЩЕ (нижний регистр, корни: «нейросет», «робот», «mrbeast»)"],
         "topics_less": ["0-8 корней тем, которые НЕ брать (провалились по сумме площадок)"], "pool": "ai|wide|равно — какой пул источников сейчас лучше",
         "best": [{{"id": "номер", "why": "почему зашёл"}}], "worst": [{{"id": "номер", "why": "почему нет"}}],
         "platform_tips": {{"youtube": ["1-3 вывода: какие темы/заголовки заходят именно на YouTube, с цифрами"], "tiktok": ["то же для TikTok"], "instagram": ["то же для Instagram"]}}}},
 "vr": {{"score": "N/10", "main": "главное одной фразой до 90 знаков", "works": [], "fails": [], "checked": ["прошлый совет → результат"], "actions": ["2-4 шага"],
         "apply": {{"hook_move": null, "hook_look": null, "sub": null}},
         "hooks": ["1-3 вывода: какие приёмы крючка / плашки / субтитры дают больший темп, с цифрами (мало данных — так и скажи)"],
         "retention": ["2-4 вывода по удержанию: где теряем зрителя (stayed_pct / avg_pct / full_pct с цифрами) и что конкретно поменять"],
         "script_tips": ["3-5 коротких правил для автора сценариев VideoRils: крючок, подача, длина, какие факты цепляют"],
         "topics_more": ["3-10 корней тем, которые брать ЧАЩЕ (нижний регистр)"], "topics_less": ["0-8 корней тем, которые НЕ брать (провалились по сумме площадок)"],
         "pains_more": ["id болей контент-плана, ролики по которым заходят ЛУЧШЕ других — только если у боли 3+ вышедших ролика с цифрами, иначе пусто"],
         "pains_less": ["id болей, ролики по которым заметно ХУЖЕ — то же правило 3+ роликов"],
         "interest": ["2-4 вывода: какие темы и крючки VideoRils дали больше просмотров (название → просмотры)"],
         "best": [{{"title": "начало названия", "why": "почему зашёл"}}], "worst": [{{"title": "начало названия", "why": "почему нет"}}]}},
 "en": {{"score": "N/10", "main": "главное одной фразой до 90 знаков", "works": [], "fails": [], "checked": [], "actions": ["2-3 шага для английского канала"]}}}}"""
    a = json_from(claude(prompt, HERE, timeout=600))
    a['date'] = str(dt.date.today())
    json.dump(a, open(ANALYSIS, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    os.makedirs(REPORTS, exist_ok=True)
    def part(name, x):
        return (f"## {name} — {x.get('score')}\n{x.get('main', '')}\n\n**Заходит**\n" + ''.join(f'- {t}\n' for t in x.get('works', []))
                + '\n**Не заходит**\n' + ''.join(f'- {t}\n' for t in x.get('fails', []))
                + (('\n**Прошлые советы — сработали?**\n' + ''.join(f'- {t}\n' for t in x['checked'])) if x.get('checked') else '')
                + (('\n**Удержание — где теряем зрителя**\n' + ''.join(f'- {t}\n' for t in x['retention'])) if x.get('retention') else '')
                + (('\n**Крючки и стиль**\n' + ''.join(f'- {t}\n' for t in x['hooks'])) if x.get('hooks') else '') + '\n**Что улучшить**\n'
                + ''.join(f'{k}. {t}\n' for k, t in enumerate(x.get('actions', []), 1))
                + (('\n**Новые идеи попробовать**\n' + ''.join(f'- {t}\n' for t in x['ideas'])) if x.get('ideas') else '')
                + (('\n**Правила для сценариев (автопилот учитывает сам)**\n' + ''.join(f'- {t}\n' for t in x['script_tips'])) if x.get('script_tips') else '') + '\n')
    with open(os.path.join(REPORTS, f"{a['date']}.md"), 'w', encoding='utf-8') as f:
        f.write(f"# Разбор {a['date']}\n\n" + part('Host', a.get('na', {})) + part('Host EN', a.get('en', {})) + part('VideoRils', a.get('vr', {})) + f"## Цифры\n{summary(db['last'])}\n")
    try:
        html_report(a, db, vids, vr_rows)
    except Exception as e:
        log('отчёт html не собрался:', e)
    log('разбор дня ✓ Host', a.get('na', {}).get('score'), '· VideoRils', a.get('vr', {}).get('score'))
    return a


def html_report(a, db, vids, vr_rows=()):
    """Красивый отчёт для кнопки «📊 Разбор» в окне программы: reports/{date}.html и reports/latest.html"""
    from html import escape as E
    def ul(t, xs, cls=''):
        return f'<h3>{t}</h3><ul class="{cls}">' + ''.join(f'<li>{E(str(x))}</li>' for x in xs) + '</ul>' if xs else ''
    def block(name, x, extra=''):
        return (f'<section><h2>{name} <span class="score">{E(str(x.get("score", "—")))}</span></h2><p class="main">{E(x.get("main", ""))}</p>'
                + ul('Что интересно людям', x.get('interest', []), 'int') + ul('Заходит', x.get('works', []), 'ok') + ul('Не заходит', x.get('fails', []), 'bad')
                + ul('Прошлые советы — сработали?', x.get('checked', [])) + ul('Крючки и стиль', x.get('hooks', []))
                + ul('Что делаем', x.get('actions', [])) + ul('Новые идеи попробовать', x.get('ideas', []))
                + ul('Правила для сценариев (автопилот учитывает сам)', x.get('script_tips', []))
                + (f'<h3>Темы</h3><p>чаще: <b>{E(", ".join(x.get("topics_more", [])))}</b><br>реже: {E(", ".join(x.get("topics_less", [])) or "—")}'
                   f'<br>источники: {E(str(x.get("pool", "—")))}</p>' if x.get('topics_more') else '') + extra + '</section>')
    best = {str(b.get('id')): b.get('why', '') for b in a.get('na', {}).get('best', [])}
    worst = {str(b.get('id')): b.get('why', '') for b in a.get('na', {}).get('worst', [])}
    tr = ''
    for r in vids:
        v = r['просмотры']; tot = sum(x or 0 for x in v.values())
        mark = ' class="best"' if r['id'] in best else ' class="worst"' if r['id'] in worst else ''
        why = best.get(r['id']) or worst.get(r['id']) or ''
        tr += (f'<tr{mark}><td>#{r["id"]}<br><small>{r["вышел"][5:].replace("T", " ")}</small></td><td>{E(r["заголовок"])}<br><small>{E(str(r["источник"]))} · {E(str(r["тон"]))} · {E(str(r["кружок"]))}'
               f' · {E(str(r.get("субтитры") or "—"))}</small>{"<br><i>" + E(why) + "</i>" if why else ""}</td>'
               + ''.join(f'<td class="n">{v.get(k, "—") if v.get(k) is not None else "—"}</td>' for k in ('youtube', 'tiktok', 'instagram', 'vk')) + f'<td class="n"><b>{tot}</b><br><small>{r.get("в_час") or "—"}/ч</small></td></tr>')
    table = ('<h3>Каждый ролик</h3><table><tr><th>Ролик</th><th>Тема и как сделан</th><th>YouTube</th><th>TikTok</th><th>Instagram</th><th>VK</th><th>Всего</th></tr>' + tr + '</table>'
             if tr else '<h3>Каждый ролик</h3><p>Ролики автопилота ещё не вышли — таблица появится после первых публикаций.</p>')
    css = """body{font:16px/1.5 'Segoe UI',sans-serif;background:#f6f6f8;color:#222;margin:0;padding:24px}.wrap{max-width:980px;margin:auto}
section{background:#fff;border-radius:14px;padding:18px 24px;margin:16px 0;box-shadow:0 1px 4px #0001}h1{margin:0}h2{margin:4px 0}
.score{background:#222;color:#fff;border-radius:8px;padding:2px 10px;font-size:18px}.main{font-size:18px;font-weight:600}
ul.ok li::marker{content:'✅ '}ul.bad li::marker{content:'❌ '}ul.int li::marker{content:'👀 '}table{border-collapse:collapse;width:100%}
td,th{border-bottom:1px solid #eee;padding:6px 8px;text-align:left;vertical-align:top}.n{text-align:right;white-space:nowrap}
tr.best{background:#eaffef}tr.worst{background:#fff0f0}small{color:#777}pre{white-space:pre-wrap;color:#555}"""
    page = (f'<!doctype html><meta charset="utf-8"><title>Разбор {a["date"]}</title><style>{css}</style><div class="wrap"><h1>Разбор дня — {a["date"]}</h1>'
            + block('Host', a.get('na', {}), table) + block('Host EN', a.get('en', {})) + block('VideoRils', a.get('vr', {}), vr_table(vr_rows)) + f'<section><h3>Цифры</h3><pre>{E(summary(db["last"]))}</pre></section></div>')
    for fn in (f'{a["date"]}.html', 'latest.html'):
        open(os.path.join(REPORTS, fn), 'w', encoding='utf-8').write(page)


def _allowed():
    """Из чего разбор может выбирать в apply — ровно те значения, которые понимают автопилоты"""
    out = {'na': {'tone': sorted(set(CFG.get('tones', []))), 'layout': [l.get('name') for l in CFG.get('layouts', [])], 'sub_style': CFG.get('sub_styles', [])}, 'vr': {}}
    try:
        import write_plan
        out['na']['cta'] = [x.split(':')[0].strip() for x in write_plan.CTAS]
    except Exception:
        pass
    try:
        import importlib.util, sys
        sys.path.insert(0, VR_DIR)
        import hookfx
        out['vr'] = {'hook_move': hookfx.HOOK_MOVES, 'hook_look': hookfx.HOOK_LOOKS}
        src = open(os.path.join(VR_DIR, 'generate.py'), encoding='utf-8').read()
        out['vr']['sub'] = json.loads(re.search(r'^SUB_STYLES = (\[[^\]]*\])', src, re.M).group(1))
    except Exception:
        pass
    return out


def vr_table(rows):
    from html import escape as E
    tr = ''.join(f'<tr><td><small>{r["вышел"][5:].replace("T", " ")}</small></td><td>{E(r["тема"])}<br><small>{E(str(r.get("крючок") or "—"))} · {E(str(r.get("приём_крючка") or "—"))}'
                 f' · {E(str(r.get("плашка_крючка") or "—"))} · {E(str(r.get("субтитры") or "—"))}</small></td>'
                 + ''.join(f'<td class="n">{r["просмотры"].get(k) if r["просмотры"].get(k) is not None else "—"}</td>' for k in ('youtube', 'tiktok', 'vk', 'facebook'))
                 + f'<td class="n"><b>{r["всего"]}</b><br><small>{r.get("в_час") or "—"}/ч</small></td></tr>' for r in rows)
    return ('<h3>Каждый ролик</h3><table><tr><th>Вышел</th><th>Тема · крючок · приём · плашка · субтитры</th><th>YouTube</th><th>TikTok</th><th>VK</th><th>Facebook</th><th>Всего</th></tr>'
            + tr + '</table>') if tr else ''


def run():
    """Из pilot.py: цифры раз в 3 ч, разбор раз в сутки (после первого замера дня)"""
    if due(STATS, 3):
        db = collect()
    else:
        db = _load(STATS, {'days': {}})
    if db.get('last') and _load(ANALYSIS, {}).get('date') != str(dt.date.today()):
        _try('разбор дня', analyze, db)


if __name__ == '__main__':
    import sys
    db = collect()
    if '--analyze' in sys.argv:
        print(json.dumps(analyze(db), ensure_ascii=False, indent=1))
