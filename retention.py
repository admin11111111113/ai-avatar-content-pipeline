# Удержание по каждому ролику: просмотры не говорят, ПОЧЕМУ ролик не залетел — это говорит удержание.
# YouTube Студия: «Продолжили смотреть» (сколько % не пролистали сразу), средняя длительность просмотра, +подписчики.
# TikTok Студия: среднее время просмотра, «Просмотрели видео полностью», новые подписчики.
# Ролик меряем раз в ~20 ч первые 7 дней после выхода, дальше цифры почти не меняются. Кэш — retention.json.
import json, os, re, time
import datetime as dt
from pilot_common import HERE, log

RET = os.path.join(HERE, 'retention.json')
FRESH_DAYS, EVERY_H, PER_RUN = 7, 20, 12      # PER_RUN — страниц за замер на площадку: Chrome общий с автопилотами


def load():
    try:
        return json.load(open(RET, encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def save(db):
    json.dump(db, open(RET, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)


def _sec(s):
    """«0:14» / «1:05» / «12s» / «7,3s» → секунды"""
    s = (s or '').strip().replace(',', '.')
    m = re.fullmatch(r'(\d+):(\d\d)', s)
    if m:
        return int(m.group(1)) * 60 + int(m.group(2))
    m = re.fullmatch(r'([\d.]+)\s*s', s)
    return float(m.group(1)) if m else None


def _pct(s):
    m = re.match(r'\s*([\d\s]+(?:[.,]\d+)?)\s*%', s or '')
    return float(m.group(1).replace(' ', '').replace(',', '.')) if m else None


def _after(t, label):
    m = re.search(re.escape(label) + r'\s*\n\s*([^\n]+)', t)
    return m.group(1).strip() if m else None


def _page(ctx, url, ready, wait=40):
    pg = ctx.new_page()
    try:
        pg.goto(url, timeout=60000, wait_until='domcontentloaded')
        t = ''
        for _ in range(wait // 2):                 # Студии дорисовывают цифры долго — ждём нужную надпись
            time.sleep(2)
            t = pg.inner_text('body')
            if any(r in t for r in ready):
                time.sleep(2); return pg.inner_text('body')
        return t
    finally:
        pg.close()


def yt_one(ctx, vid):
    t = _page(ctx, f'https://studio.youtube.com/video/{vid}/analytics/tab-overview/period-default',
              ('Продолжили смотреть', 'нет данных об удержании'))
    if 'Произошла ошибка' in t[:300] or 'Выберите аккаунт' in t[:300]:
        raise RuntimeError('нет доступа к Студии')
    r = {'stayed_pct': _pct(_after(t, 'Продолжили смотреть')), 'avg_s': _sec(_after(t, 'Средняя продолжительность просмотра'))}
    m = re.search(r'Средняя продолжительность просмотра\s*\n[^\n]*\n\s*\d+:\d\d\s*/\s*(\d+:\d\d)', t)
    r['len_s'] = _sec(m.group(1)) if m else None
    if r['avg_s'] and r['len_s']:
        r['avg_pct'] = round(100 * r['avg_s'] / r['len_s'])
    sub = _after(t, 'Подписчики')
    r['subs'] = int(sub.replace('+', '').replace('−', '-')) if sub and re.fullmatch(r'[+−-]?\d+', sub) else 0
    m = re.search(r'Ключевые моменты для удержания аудитории\s*\n([^\n]+)', t)
    if m:
        r['note'] = m.group(1)[:140]
    return r if r['stayed_pct'] is not None or r['avg_s'] is not None else {'nodata': True}   # «пока нет данных» — перемерим через EVERY_H


def tt_ids(ctx):
    """Ролики из TikTok Студии: id → подпись. Список виртуальный — собираем ссылки на каждом шаге прокрутки"""
    pg = ctx.new_page()
    out = {}
    try:
        pg.goto('https://www.tiktok.com/tiktokstudio/content', timeout=60000, wait_until='domcontentloaded'); time.sleep(12)
        for _ in range(25):
            for href, txt in pg.eval_on_selector_all('a[href*="/video/"]', 'els => els.map(e => [e.href, e.innerText])'):
                m = re.search(r'/video/(\d+)', href)
                if m and txt.strip():
                    out.setdefault(m.group(1), txt.strip()[:90])
            pg.mouse.move(700, 600); pg.mouse.wheel(0, 700); time.sleep(1.5)
    finally:
        pg.close()
    return out


def tt_one(ctx, vid):
    t = _page(ctx, f'https://www.tiktok.com/tiktokstudio/analytics/{vid}', ('Среднее время просмотра',))
    if 'переключите статус публикации на публичный' in t:   # отложенный: вернём дату выхода
        m = re.search(r'Опубликовано\s+(\d\d)\.(\d\d)\.(\d{4})', t)
        return f'{m.group(3)}-{m.group(2)}-{m.group(1)}' if m else dt.date.today().isoformat()
    views = _after(t, 'Просмотры видео')
    r = {'views': int(re.sub(r'\D', '', views)) if views and re.sub(r'\D', '', views) else None,
         'avg_s': _sec(_after(t, 'Среднее время просмотра')), 'full_pct': _pct(_after(t, 'Просмотрели видео полностью'))}
    sub = _after(t, 'Новые подписчики')
    r['subs'] = int(sub) if sub and sub.isdigit() else 0
    return r if r['views'] else {'nodata': True}


def _due(rec, published):
    if not rec:
        return True
    age = (dt.datetime.now() - dt.datetime.fromisoformat(published)).days if published else 0
    last = dt.datetime.fromisoformat(rec['at'])
    return age < FRESH_DAYS and (dt.datetime.now() - last).total_seconds() > EVERY_H * 3600


def measure(ctx, project, yt_videos=None, tiktok=True):
    """Домерить удержание для project ('vr'/'na') в этом Chrome. yt_videos — список из stats.youtube (id, title)"""
    db = load()
    n = 0
    for v in (yt_videos or [])[:40]:              # свежие сверху
        k = f"yt:{v['id']}"
        rec = db.get(k)
        if n >= PER_RUN or not _due(rec, rec and rec.get('first')):
            continue
        n += 1
        try:
            r = yt_one(ctx, v['id'])
        except RuntimeError as e:
            log(f'удержание YouTube {project}:', e); break
        except Exception as e:
            log(f'удержание YouTube {v["id"]}:', str(e)[:100]); continue
        if r:
            db[k] = {**r, 'p': project, 'title': v.get('title', '')[:90], 'at': dt.datetime.now().isoformat(timespec='minutes'),
                     'first': (rec or {}).get('first') or dt.datetime.now().isoformat(timespec='minutes')}
            save(db)
    if tiktok:
        n = 0
        try:
            ids = tt_ids(ctx)
        except Exception as e:
            log(f'удержание TikTok {project}: список не прочитал —', str(e)[:100]); ids = {}
        pages = 0
        for vid, title in ids.items():
            k = f'tt:{vid}'
            rec = db.get(k)
            if rec and rec.get('sched'):           # в отложке: до даты выхода страницу не открываем
                if rec['sched'] > dt.date.today().isoformat():
                    continue
                rec = None
            if n >= PER_RUN or pages >= 4 * PER_RUN or not _due(rec, rec and rec.get('first')):
                continue
            pages += 1
            try:
                r = tt_one(ctx, vid)
            except Exception as e:
                log(f'удержание TikTok {vid}:', str(e)[:100]); continue
            if isinstance(r, str):                  # дата выхода отложенного ролика
                db[k] = {'sched': r}; save(db); continue
            n += 1
            if r:
                db[k] = {**r, 'p': project, 'title': title, 'at': dt.datetime.now().isoformat(timespec='minutes'),
                         'first': (rec or {}).get('first') or dt.datetime.now().isoformat(timespec='minutes')}
                save(db)
    return db


def attach(snap):
    """Кладёт удержание в видео замера (v['ret']) — дальше per_video несёт его в разбор рядом с просмотрами"""
    db = load()
    key = lambda s: re.sub(r'\W+', '', (s or '').lower())[:25]
    tt = {key(r['title']): r for k, r in db.items() if k.startswith('tt:') and r.get('title')}
    for proj in ('na', 'vr'):
        for pl, d in (snap.get(proj) or {}).items():
            for v in (d or {}).get('videos', []) if isinstance(d, dict) else []:
                r = db.get(f"yt:{v.get('id')}") if pl.startswith('youtube') else tt.get(key(v.get('title'))) if pl == 'tiktok' else None
                if r:
                    v['ret'] = {k: r[k] for k in ('stayed_pct', 'avg_s', 'len_s', 'avg_pct', 'full_pct', 'subs', 'note') if r.get(k) is not None}
