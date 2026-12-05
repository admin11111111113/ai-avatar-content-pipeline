# Автопилот английского Host (US YouTube-канал + Facebook-Страница): каждый час (Планировщик, :40 — не в одно время с русским :10).
# Берём свежие русские ролики, которых ещё нет на английском → en_make (EN-сценарий, HeyGen по-английски, монтаж) →
# отложенная публикация в US-канал на ближайший свободный вечерний слот по Нью-Йорку. Не больше builds_per_day_en в сутки.
#   python en_pilot.py            — обычный прогон
#   python en_pilot.py --only 14  — сделать и выложить EN-версию ролика #14
import datetime as dt, json, msvcrt, os, sys, time
from zoneinfo import ZoneInfo
from playwright.sync_api import sync_playwright
from pilot_common import CFG, HERE, log, ensure_chrome
import heygen_budget

NY = ZoneInfo('America/New_York')
STATE = os.path.join(HERE, 'en_state.json')
SLOTS = CFG.get('slots_en', ['12:00', '19:00'])  # время публикации по Нью-Йорку: обед и вечер — пики Shorts в США
PORT, PROFILE = CFG.get('en_cdp', 9336), CFG.get('en_profile', '')


def load():
    try:
        return json.load(open(STATE, encoding='utf-8'))
    except (OSError, ValueError):
        return {'items': []}


def save(st):
    json.dump(st, open(STATE + '.tmp', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    os.replace(STATE + '.tmp', STATE)


def next_slot(st):
    """Ближайший свободный слот по Нью-Йорку, не раньше чем через 2 часа"""
    taken = {i['at'] for i in st['items'] if i.get('at')}
    d = dt.datetime.now(NY) + dt.timedelta(hours=2)
    for k in range(60):
        day = (d + dt.timedelta(days=k // len(SLOTS))).date()
        for s in SLOTS:
            h, m = map(int, s.split(':'))
            t = dt.datetime(day.year, day.month, day.day, h, m, tzinfo=NY)
            if t > d and t.isoformat() not in taken:
                return t
    raise RuntimeError('нет свободного слота')


def publish(item, st):
    """YouTube и Facebook — на одно и то же время (item['at']). Сбой Facebook не мешает YouTube и дожмётся следующим прогоном."""
    import pub_yt, pub_fb
    ensure_chrome(PORT, PROFILE)
    when = dt.datetime.fromisoformat(item['at'])
    with sync_playwright() as p:
        import winpos
        from pilot_common import connect_cdp
        br = connect_cdp(p, PORT, PROFILE)       # зависший Chrome — перезапуск
        winpos.hide(br)
        ctx = br.contexts[0]
        if not item['posted'].get('youtube'):
            pg = next((x for x in ctx.pages if 'studio.youtube.com' in x.url), None) or ctx.new_page()
            if not pub_yt.logged_in(pg, pub_yt.CH_EN):
                raise RuntimeError('нет входа в US-канал YouTube (Chrome английского Host)')
            pub_yt.upload(pg, item['video'], item['yt_title'], item['caption'], when, ch=pub_yt.CH_EN, en=True)
            item['posted']['youtube'] = 'ok'; save(st)
            log(f'EN #{item["id"]} → US YouTube ✅ {item["at"][:16]} NY')
        if not item['posted'].get('facebook'):
            try:
                pg = next((x for x in ctx.pages if 'facebook.com' in x.url), None) or ctx.new_page()
                if not pub_fb.logged_in(pg):
                    raise RuntimeError('нет входа в Facebook (Chrome английского Host)')
                soon = when < dt.datetime.now(NY) + dt.timedelta(minutes=20)   # время уже прошло — выкладываем сразу
                pub_fb.upload(pg, item['video'], item['caption'], None if soon else when, log=log)
                item['posted']['facebook'] = 'ok'; save(st)
                log(f'EN #{item["id"]} → Facebook ✅ {"сразу" if soon else item["at"][:16] + " NY"}')
            except Exception as e:
                log(f'EN #{item["id"]}: Facebook не вышел —', str(e)[:200])


def make_and_post(st, n):
    import en_make
    video = en_make.make(n)
    plan = json.load(open(os.path.join(HERE, 'work', f'en{n}', 'plan.json'), encoding='utf-8'))
    item = {'id': str(n), 'video': video, 'yt_title': plan['yt_title'][:100], 'topic': plan['topic'],
            'caption': plan.get('caption', '') + '\n\n#shorts #viral #ai #contentcreator', 'at': next_slot(st).isoformat(),
            'made': dt.datetime.now(NY).isoformat(), 'posted': {}}
    st['items'].append(item); save(st)
    publish(item, st)


def plan_repost(st):
    """US YouTube показывает ролик в ленте или нет совсем: по замеру 06.11 больше половины застряли на 1–50 просмотрах.
    Мёртвый (≥ 12 ч и < 50 на YouTube) перезаливаем раз — только в YouTube, 1 в день; зум + цвет и новый заголовок, чтобы не сочли дублем"""
    import subprocess, stats
    from pilot_common import claude, json_from
    today = dt.datetime.now(NY).date().isoformat()
    rr = [i for i in st['items'] if i.get('repost_of')]
    if any(i['made'][:10] == today for i in rr):
        return
    done, items = {i['repost_of'] for i in rr}, {i['id']: i for i in st['items']}
    db = stats._load(stats.STATS, {'days': {}})
    if not db.get('last'):
        return
    for r in stats.en_per_video(db):
        i, yt = items.get(r['id']), r['просмотры'].get('youtube')
        if not i or i.get('repost_of') or r['id'] in done or yt is None or yt >= 50 or r['часов_в_сети'] < 12 or not os.path.exists(i['video']):
            continue
        dst = i['video'].replace('.mp4', 'r.mp4')
        subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', i['video'], '-vf', 'scale=iw*1.04:ih*1.04,crop=1080:1920,eq=saturation=1.06:brightness=0.01',
                        '-c:v', 'libx264', '-crf', '21', '-preset', 'medium', '-c:a', 'copy', '-movflags', '+faststart', dst],
                       check=True, capture_output=True, creationflags=0x08000000)
        title = ''
        try:
            title = json_from(claude(f"""A YouTube Short got no reach; we re-upload it. Topic: {i.get('topic')}. Old title: «{i['yt_title']}».
Write a NEW title in English, different first words, stronger curiosity hook with a number, up to 80 chars + #shorts.
Answer ONLY JSON: {{"yt_title": "..."}}""", HERE, timeout=300)).get('yt_title', '')
        except Exception as e:
            log('EN перезалив: заголовок не написался —', str(e)[:80])
        item = {**i, 'id': f"{i['id']}r", 'video': dst, 'repost_of': i['id'], 'yt_title': (title or '🔥 ' + i['yt_title'])[:100],
                'at': next_slot(st).isoformat(), 'made': dt.datetime.now(NY).isoformat(), 'posted': {'facebook': 'skip'}}
        st['items'].append(item); save(st)
        log(f"EN перезалив #{i['id']} (YouTube {yt} за {r['часов_в_сети']} ч) → {item['at'][:16]} NY")
        publish(item, st)
        return


def make_own(st):
    """14.11: свой источник для US-канала (не тот, что у русского). Оба канала Host умерли в один вечер 12.11 —
    одинаковые ролики на двух каналах YouTube мог счесть дублями. Номер 5000+ — «виртуальный» RU-план без HeyGen-рендера."""
    import find_viral, write_plan
    ru_path = os.path.join(HERE, 'pilot_state.json')
    ru = json.load(open(ru_path, encoding='utf-8'))      # тот же pilot.lock держим мы — русский сейчас не пишет состояние
    used = list(dict.fromkeys(ru.get('used_src', []) + st.setdefault('used_src', [])))
    k = st.get('own_next', 5001)
    pool = CFG['pools'][k % len(CFG['pools'])]
    stop = [w.lower() for w in CFG.get('topic_stop', [])]
    cands = [c for c in find_viral.candidates(used, pool=pool)
             if not any(w in (c.get('title', '') + ' ' + c.get('author', '')).lower() for w in stop)]
    boost = [w.lower() for w in CFG.get('topic_boost', [])]   # 05.12: как у RU — семья/пары, знаменитости, фильмы/мультики вперёд
    cands.sort(key=lambda c: -min(2, sum(w in (c.get('title', '') + ' ' + c.get('author', '') + ' ' + c.get('description', '')[:300]).lower() for w in boost)))
    recent = {i.get('author') for i in st['items'][-3:]}
    cands = [c for c in cands if c.get('author') not in recent] + [c for c in cands if c.get('author') in recent]
    tone = CFG['tones'][k % len(CFG['tones'])]
    lay = CFG['layouts'][(k * 3) % len(CFG['layouts'])]
    work = os.path.join(HERE, 'work', f'n{k}')
    for c in cands[:6]:
        st['used_src'].append(c['id']); save(st)
        ru.setdefault('used_src', []).append(c['id'])    # и русский этот источник больше не возьмёт
        json.dump(ru, open(ru_path + '.tmp', 'w', encoding='utf-8'), ensure_ascii=False, indent=1); os.replace(ru_path + '.tmp', ru_path)
        try:
            plan, why = write_plan.write(c, work, tone)
        except Exception as e:
            log(f'EN свой источник {c["id"]}: сценарий не вышел —', str(e)[:150]); continue
        if not plan:
            log(f'EN свой источник {c["id"]} пропущен: {why}'); continue
        json.dump(plan, open(os.path.join(work, 'plan.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        ep = {'react': {'src': plan['src'], 'src_start': plan.get('src_start', 0), 'lead': lay.get('lead', 2.0), 'bg_volume': 0.1,
                        'credit': f"Video: {c['author']} / YouTube", 'layout': lay['layout'],
                        **{x: lay[x] for x in ('intro', 'pip_d', 'pip_y', 'bob', 'pip_crop', 'pip_side', 'avatar_w', 'ring', 'enter') if x in lay}},
              'exp': {'tone': tone, 'src': c['url'], 'src_x': c.get('x'), 'pool': pool, 'lay': lay.get('name', lay['layout']), 'own': True}}
        json.dump(ep, open(os.path.join(HERE, 'plans', f'n{k}.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        st['own_next'] = k + 1; save(st)
        log(f'EN свой источник #{k}: {plan["topic"][:70]} ← {c["url"]}')
        return k
    raise RuntimeError('EN: свой источник не нашёлся')


def candidates(st):
    """Русские ролики (новые первыми), которых ещё нет на английском"""
    ru = json.load(open(os.path.join(HERE, 'pilot_state.json'), encoding='utf-8'))
    done = {i['id'] for i in st['items']}
    ids = [i['id'] for i in ru['items'] + ru.get('reserve', []) if os.path.exists(os.path.join(HERE, 'work', f"n{i['id']}", 'plan.json'))]
    return [int(i) for i in sorted(set(ids), key=int, reverse=True) if i not in done]


def main():
    lockf = open(os.path.join(HERE, 'pilot.lock'), 'w')   # тот же замок, что у русского: HeyGen-браузер один
    try:
        msvcrt.locking(lockf.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        log('EN: русский автопилот работает — пропускаю'); return
    try:                                         # 15.11: кто держит замок — для журнала русского
        import time as _t; open(os.path.join(HERE, 'pilot.lock.pid'), 'w', encoding='utf-8').write(f'{os.getpid()} {_t.time()}')
    except OSError:
        pass
    st = load()
    for i in st['items']:                        # прошлый раз ролик собрался, но не выложился (YouTube/Facebook) — дожимаем
        if not (i['posted'].get('youtube') and i['posted'].get('facebook')) and os.path.exists(i['video']):
            try:
                if not i['posted'].get('youtube') and dt.datetime.fromisoformat(i['at']) < dt.datetime.now(NY) + dt.timedelta(hours=1):
                    i['at'] = next_slot(st).isoformat()
                publish(i, st)
            except Exception as e:
                log('EN: выкладка не вышла:', e); return
    if '--only' in sys.argv:
        make_and_post(st, int(sys.argv[sys.argv.index('--only') + 1])); return
    try:
        if not CFG.get('repost_off'):            # 14.11: перезаливы своих же роликов = дубли для YouTube, выключено вместе с RU
            plan_repost(st)
    except Exception as e:
        log('EN перезалив ❌', str(e)[:150])
    today = dt.datetime.now(NY).date().isoformat()
    made = sum(1 for i in st['items'] if i['made'][:10] == today and not i.get('repost_of'))   # перезаливы HeyGen не тратят и запасом не считаются
    ahead = sum(1 for i in st['items'] if i.get('at') and dt.datetime.fromisoformat(i['at']) > dt.datetime.now(NY) and not i.get('repost_of'))
    want = len(SLOTS) * 2                        # запас — на 2 дня вперёд
    own = CFG.get('en_own_sources', True)        # 14.11: свои источники, не переводы русских роликов
    if CFG.get('heygen_off'):                    # 27.11: HeyGen без оплаты — EN не собираем
        log('EN: HeyGen выключен (heygen_off) — сборки нет'); return
    for n in (iter(int, 1) if own else candidates(st)):
        if ahead >= want or (made >= heygen_budget.cap('builds_per_day_en') and (ahead >= len(SLOTS) or heygen_budget.cap('builds_per_day_en') < CFG.get('builds_per_day_en', 2))):   # запаса меньше суток — дневной лимит не держит
            break
        try:
            if own: n = make_own(st)
            make_and_post(st, n); made += 1; ahead += 1
        except Exception as e:
            log(f'EN #{n}: сбой —', str(e)[:200]); break


if __name__ == '__main__':
    log('=== EN запуск ===')
    main()
    try:
        import tabs; tabs.tidy_after(tabs.VR_LOCK, (CFG.get('en_cdp', 9336),))
    except Exception:
        pass
    log('=== EN готово ===')
