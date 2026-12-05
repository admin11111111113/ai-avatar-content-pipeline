# Поиск залетевших Shorts: свежие ролики каналов, «выброс» = просмотры / медиана канала. python find_viral.py — печать топа
import json, statistics, subprocess, datetime as dt
from concurrent.futures import ThreadPoolExecutor
from pilot_common import CFG, log


LAST_ERR = ['']


def _yt(args, tries=3):
    """yt-dlp с повтором: YouTube временами отказывает пачке запросов («not available»/бот-проверка) — ждём и повторяем"""
    import time
    for k in range(tries):
        try:
            r = subprocess.run(['yt-dlp'] + args, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=300,
                               env={**__import__('os').environ, 'PYTHONIOENCODING': 'utf-8', 'PYTHONUTF8': '1'})   # 23.11: без этого yt-dlp пишет в cp1251 → поток чтения падал, поиск молча давал 0
        except Exception as e:
            LAST_ERR[0] = str(e)[:200]; continue
        if r.stdout.strip():
            return json.loads(r.stdout)
        err = [l for l in (r.stderr or '').splitlines() if l.startswith('ERROR')]
        LAST_ERR[0] = (err[-1] if err else (r.stderr or '').strip()[-200:])[:200]
        if 'not available' in LAST_ERR[0] and 'shorts/' in args[-1] and k == 0:
            time.sleep(5)                        # отдельный ролик мог правда удалиться — один повтор хватит
        elif k < tries - 1:
            time.sleep(10 * (k + 1))
    return None


def _channel(h):
    try:
        e = (_yt(['--flat-playlist', '-J', '--playlist-end', '30', f'https://www.youtube.com/{h}/shorts']) or {}).get('entries') or []
    except Exception as ex:
        LAST_ERR[0] = f'{h}: {ex}'[:200]; return []
    v = [x.get('view_count') or 0 for x in e]
    if len(v) < 6:
        return []
    med = max(1, statistics.median(v))
    return [{'id': x['id'], 'channel': h, 'title': x.get('title') or '', 'views': x.get('view_count') or 0,
             'x': round((x.get('view_count') or 0) / med, 1), 'pos': k} for k, x in enumerate(e[:15])]   # первые 15 — самые свежие


def banned(text):
    t = ' ' + text.lower() + ' '
    return any(w in t for w in CFG['ban_words'])


def _search(q):
    """Поиск YouTube по запросу: просмотры есть сразу, свежесть проверяется ниже по дате загрузки"""
    try:
        e = (_yt(['--flat-playlist', '-J', f'ytsearch50:{q} #shorts']) or {}).get('entries') or []
    except Exception as ex:
        LAST_ERR[0] = f'{q}: {ex}'[:200]; return []
    return [{'id': x['id'], 'channel': x.get('channel') or '', 'title': x.get('title') or '', 'views': x.get('view_count') or 0,
             'x': round((x.get('view_count') or 0) / 100000, 1)} for x in e if (x.get('duration') or 0) <= 120]


def _gather(pool):
    """Сбор кандидатов; удачный сбор кешируется — если YouTube временно отказывает, берём кеш (до 2 сут.)"""
    import os, time
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), f'cand_cache_{pool}.json')
    try:
        cache = json.load(open(path, encoding='utf-8'))
        if time.time() - cache['t'] < 3600:      # свежий сбор за последний час — не дёргаем YouTube повторно
            return cache['items']
    except Exception:
        cache = None
    with ThreadPoolExecutor(4) as ex:
        if pool == 'ai':
            res = [c for cs in ex.map(_channel, CFG['ai_channels']) for c in cs] + [c for cs in ex.map(_search, CFG['ai_queries']) for c in cs]
        else:
            res = [c for cs in ex.map(_channel, CFG['channels']) for c in cs] + [c for cs in ex.map(_search, CFG.get('wide_queries', [])) for c in cs]
    if len(res) >= 20:
        json.dump({'t': time.time(), 'items': res}, open(path, 'w', encoding='utf-8'), ensure_ascii=False)
        return res
    if cache and time.time() - cache['t'] < 2 * 86400:
        log(f'ПОИСК {pool}: YouTube отказал ({LAST_ERR[0][:120]}) — беру кеш')
        return cache['items']
    return res


def _details(c, max_age):
    try:
        d = _yt(['-J', '--skip-download', f'https://www.youtube.com/shorts/{c["id"]}'])
    except Exception as e:
        LAST_ERR[0] = f'details: {e}'[:200]; return None
    if not d:
        return None
    age = (dt.date.today() - dt.datetime.strptime(d.get('upload_date', '19700101'), '%Y%m%d').date()).days
    if age > max_age or (d.get('duration') or 999) > 120 or banned((d.get('description') or '') + ' ' + ' '.join(d.get('tags') or [])):
        return None
    c.update(age=age, duration=d.get('duration'), author=d.get('channel') or d.get('uploader') or c['channel'],
             description=(d.get('description') or '')[:800], url=f'https://www.youtube.com/shorts/{c["id"]}')
    return c


EXTRA_STAGES = []                                 # 27.11: банк добавляет ступени (старше/меньше просмотров), когда кандидатов нет


def candidates(used=(), n=8, pool='wide'):
    """pool: ai — ролики, сделанные нейросетями (главная тема блога); wide — залетевшее на любые темы.
    Чтобы кандидаты были ВСЕГДА: сначала свежее (до 21 дня) из своего пула, мало — добираем из второго пула,
    всё ещё мало — расширяем свежесть до 45 дней и снижаем порог просмотров"""
    used = set(used)
    pools = [pool] + [p for p in CFG['pools'] if p != pool]
    found, got = [], {}
    for max_age, k in ((21, 1.0), (45, 0.5), (120, 0.5)) + tuple(EXTRA_STAGES):   # 27.11: банк расширяет поиск, если темы кончились   # 10.11: свежие хиты каналов кончились — третья ступень, до 4 мес.
        for pl in pools:
            if len(found) >= n:
                break
            if pl not in got:
                allv = _gather(pl); seen = set()
                got[pl] = [c for c in allv if not (c['id'] in seen or seen.add(c['id']))]
            lim = (100000 if pl == 'ai' else 300000) * k
            cand = [c for c in got[pl] if c['id'] not in used and c['views'] >= lim and not banned(c['title'])
                    and c['id'] not in {f['id'] for f in found}]
            cand.sort(key=lambda c: (c.get('pos', 99) >= 8, -(c['x'] * min(c['views'], 5e7) ** 0.5)))   # сначала последние 8 роликов каналов — они свежие; поиск выдаёт старые мега-хиты, все отсеивались по дате
            with ThreadPoolExecutor(6) as ex:    # подробности (дата, длина) — параллельно, для лучших
                for c in ex.map(lambda c: _details(dict(c), max_age), cand[:n * 5]):
                    if c and len(found) < n:
                        c['pool'] = pl; found.append(c)
        if len(found) >= min(n, 6):          # 5 роликов в день — нужен выбор, а не последние 3
            break
    log('найдено кандидатов:', len(found), '(' + ', '.join(f"{p}: {sum(1 for c in found if c['pool'] == p)}" for p in pools) + ')')
    if not found:
        log('ПОИСК: ничего свежего; последняя ошибка yt-dlp:', LAST_ERR[0])
    return found


if __name__ == '__main__':
    import sys
    for c in candidates(pool=sys.argv[1] if len(sys.argv) > 1 else 'wide'):
        print(f"x{c['x']:<6} {c['views']:>11,} {c['age']:>2}д {c['duration']}с {c['author']}: {c['title'][:70]}  {c['url']}")
