# Автопилот Host: каждый час (Планировщик Windows). Слот 20:00 — свежий залетевший (собираем за сутки), 17:00 — запас ready_ahead роликов (2 = 2 дня, чтобы не устаревали), не больше builds_per_day сборок в сутки, выставляет их на площадки отложенно.
#   найти залетевшее → сценарий (Claude, видит кадры) → HeyGen (аватар) → монтаж edit.py → YouTube/TikTok (отложенно),
#   Instagram/Телеграм — в момент слота (13:00 и 20:00 МСК)
import json, msvcrt, os, re, sys, time, traceback
import datetime as dt
from pilot_common import CFG, HERE, MSK, load, save, log, set_status, notify, ask_login, snap, problems_to_notify
from config import HOST, TG_URL, path as cfg_path
import heygen_budget

PROBLEMS = []


def next_slot(st, fresh=False):
    """Ближайший свободный слот. fresh — вечерний «свежий» слот (CFG fresh_slot), иначе запасные (остальные слоты)"""
    fs = CFG.get('fresh_slot')
    slots = [tuple(map(int, x.split(':'))) for x in CFG['slots_msk'] if (x == fs) == fresh or not fs]
    busy = {dt.datetime.fromisoformat(i['at']).astimezone(MSK).replace(second=0, microsecond=0) for i in st['items']}
    now = dt.datetime.now(MSK) + dt.timedelta(hours=1)
    day = now.date()
    while True:
        for h, m in slots:
            t = dt.datetime(day.year, day.month, day.day, h, m, tzinfo=MSK)
            if t > now and t not in busy:
                return t
        day += dt.timedelta(days=1)


def is_fresh(i):
    return CFG.get('fresh_slot') and dt.datetime.fromisoformat(i['at']).astimezone(MSK).strftime('%H:%M') == CFG['fresh_slot']


def _words(t):
    return {w[:6] for w in re.findall(r'[a-zа-яё0-9]{4,}', t.lower())} - {'нейро', 'видео', 'ролик', 'залет', 'почем', 'прост',
                                                                         'просм', 'милли', 'which', 'shorts', 'фанат'}


def same_topic(text, st, last=40):
    """Одно и то же не снимаем: тема почти совпадает с одним из последних роликов (по ключевым словам) — номер того ролика"""
    a = _words(text)
    for i in st['items'][-last:]:
        b = _words(i.get('topic', '') + ' ' + i.get('yt_title', ''))
        if a and b and len(a & b) >= 3 and len(a & b) / min(len(a), len(b)) >= 0.3:
            return i['id']
    return None


def make_one(st, fresh=False, reserve=False):
    import find_viral, write_plan, hg_make, edit
    n = st['next_id']
    try:
        try:                                     # уроки ежедневного разбора: какие темы людям интересны, какой пул источников лучше
            ana = json.load(open(os.path.join(HERE, 'analysis.json'), encoding='utf-8')).get('na', {})
        except (OSError, ValueError):
            ana = {}
        pool = CFG['pools'][n % len(CFG['pools'])]
        if ana.get('pool') in CFG['pools'] and n % 3:     # лучший пул — 2 ролика из 3, третий всё равно пробуем другой
            pool = ana['pool']
        cands = find_viral.candidates(st['used_src'], pool=pool)
        more = [w.lower() for w in ana.get('topics_more', []) if len(w) > 2]
        less = [w.lower() for w in ana.get('topics_less', []) if len(w) > 2]
        try:                                     # авторы наших хитов (сумма по всем площадкам ≥ 1.3× медианы) — их ролики вперёд
            import stats
            tot = [(x['источник'], sum((x.get('просмотры') or {}).values())) for x in stats.per_video(stats._load(stats.STATS, {'days': {}}))[0]
                   if x.get('часов_в_сети', 0) >= 12]
            med = sorted(t for _, t in tot)[len(tot) // 2] if tot else 0
            hit_auth = {a.lower() for a, t in tot if med and t >= 1.3 * med}
        except Exception:
            hit_auth = set()
        def text(c):
            return (c.get('title', '') + ' ' + c.get('author', '') + ' ' + c.get('description', '')[:300]).lower()
        stop = [w.lower() for w in CFG.get('topic_stop', [])]   # техника/бренды/BBC — по цифрам 06.11 медиана вдвое ниже звёзд и еды, режем всегда
        cands = [c for c in cands if not any(w in text(c) for w in stop)]
        if less:                                 # провальные темы — не берём совсем (если останется из чего выбрать)
            keep = [c for c in cands if not any(w in text(c) for w in less)]
            if len(keep) >= 3: cands = keep
        boost = [w.lower() for w in CFG.get('topic_boost', [])]   # 05.12 владелец «делай»: семья/пары, знаменитости, фильмы/мультики — по цифрам с 12.11 только они получают ленту
        if more or hit_auth or boost:            # стрельнувшие темы и авторы хитов — в приоритет
            def interest(c):
                return 3 * sum(w in text(c) for w in more) + 4 * ((c.get('author') or '').lower() in hit_auth) + 5 * min(2, sum(w in text(c) for w in boost))
            cands.sort(key=lambda c: -interest(c))
        if fresh:                                # свежий слот: сначала ролики не старше fresh_max_age дней (внутри — порядок интереса)
            cands.sort(key=lambda c: c.get('age', 99) > CFG.get('fresh_max_age', 3))
        recent = {i.get('author') for i in st['items'][-2:]}
   # разнообразие: не два ролика подряд с одного канала
        cands = [c for c in cands if c.get('author') not in recent] + [c for c in cands if c.get('author') in recent]
        set_status('find', bool(cands), f'кандидатов: {len(cands)}' if cands else 'ничего свежего не нашлось')
    except Exception as e:
        set_status('find', False, f'сбой: {str(e)[:80]}'); raise
    tone = CFG['tones'][n % len(CFG['tones'])]
    lay = CFG['layouts'][n % len(CFG['layouts'])]
    sub = CFG.get('sub_styles', ['karaoke'])[(n + n // 5) % len(CFG.get('sub_styles', ['karaoke']))]   # сдвиг — кружок и субтитры не ходят парой
    cta = None
    ap = ana.get('apply') or {}                  # разбор дня по цифрам выбрал лучшее — ставим в 2 из 3 роликов, третий проверяет другие варианты
    if ap and n % 3:
        tone = ap.get('tone') if ap.get('tone') in CFG['tones'] else tone
        lay = next((l for l in CFG['layouts'] if l.get('name') == ap.get('layout')), lay)
        sub = ap.get('sub_style') if ap.get('sub_style') in CFG.get('sub_styles', []) else sub
        cta = ap.get('cta')
        log(f'#{n} по разбору: тон {tone}, кружок {lay.get("name")}, субтитры {sub}, концовка {cta or "по очереди"}')
    tpl = CFG['templates'][n % len(CFG['templates'])]
    import hg_make as _hg
    look = _hg.LOOKS[(n * 7) % len(_hg.LOOKS)]          # каждый ролик — другой образ (шаг 7: соседние ролики в разных интерьерах)
    work = os.path.join(HERE, 'work', f'n{n}')
    resume = os.path.join(work, 'resume.json')  # прошлый прогон упал на этом ролике — продолжаем его (сценарий/рендер уже оплачены)
    if os.path.exists(resume):
        r = json.load(open(resume, encoding='utf-8')); cands = [r['c']]
        log(f'#{n} продолжаю прерванный ролик')
    for c in cands:
        if os.path.exists(resume):
            plan = write_plan.check(json.load(open(os.path.join(work, 'plan.json'), encoding='utf-8')))   # старый план мог быть с битыми карточками
        else:
            st['used_src'].append(c['id']); save(st)
            try:
                plan, why = write_plan.write(c, work, tone, cta)
                set_status('writer', True, f"последний сценарий: {plan['writer'] if plan else 'пропуск'}")
            except Exception as e:
                log(f'сценарий для {c["id"]} не вышел:', e); set_status('writer', False, f'сбой: {str(e)[:80]}'); continue
            if not plan:
                log(f'{c["id"]} пропущен: {why}'); continue
            dup = same_topic(plan['topic'] + ' ' + c.get('title', ''), st)
            if dup:
                log(f'{c["id"]} пропущен: та же тема, что у #{dup}'); continue
            json.dump({'c': c}, open(resume, 'w', encoding='utf-8'), ensure_ascii=False)
        log(f'#{n} {plan["topic"]} ({tone}, {lay.get("name", lay["layout"])}) ← {c["url"]}')
        raw = os.path.join(HERE, 'in', f'n{n}.mp4')
        try:
          if os.path.exists(resume) and os.path.exists(raw) and os.path.getsize(raw) > 1_000_000:
            log(f'#{n} HeyGen-ролик уже скачан — беру его, кредиты не трачу')   # упал монтаж, а не HeyGen
          else:
            try:
                hg_make.make(tpl['url'], f'{HOST} {n} — {plan["topic"][:40]}', plan['tts'], raw, look)
            except hg_make.NoLogin:
                if not hg_make.relogin():
                    raise
                hg_make.make(tpl['url'], f'{HOST} {n} — {plan["topic"][:40]}', plan['tts'], raw, look)
            set_status('heygen', True, 'ролик сделан')
            try:                                 # слушаем голос: слово исковеркано/прочитано по буквам — в лог и окно
                sys.path.insert(0, cfg_path('voice_qa_dir')); import qa
                ok, probs, _ = qa.check(raw, plan['tts'])
                log(f'#{n} звучание ' + ('✓' if ok else '⚠ ' + '; '.join(probs[:3])))
                if not ok:
                    set_status('heygen', False, 'ролик сделан, но голос коверкает слова: ' + '; '.join(probs[:2])[:90])
            except Exception as e:
                log('проверка звучания не сработала:', e)
        except Exception as e:
            set_status('heygen', False, f'сбой: {str(e)[:80]} — проверьте вход и кредиты'); raise
        ep = {'video': os.path.relpath(raw, HERE), 'out': f'out/n{n}.mp4', 'speed': CFG['speed'],
              'react': {'src': plan['src'], 'src_start': plan.get('src_start', 0), 'lead': lay.get('lead', 2.0), 'bg_volume': 0.1,
                        'credit': f"Видео: {c['author']} / YouTube", 'layout': lay['layout'], **{k: lay[k] for k in ('intro', 'pip_d', 'pip_y', 'bob', 'pip_crop', 'pip_side', 'avatar_w', 'ring', 'enter') if k in lay}},
              'script': plan['tts'], 'hook': {'text': plan['hook'], 'dur': 3.0, 'sub': plan.get('hook_sub', '')}, 'cta_badge': plan.get('cta_badge'), 'fx': plan.get('fx', []),
              'sub_style': sub,
              'fix': plan.get('fix', {}), 'keywords': plan.get('keywords', []),   # sub_style: сдвиг — кружок и субтитры не ходят парой
              'inserts': plan['inserts'], 'sounds': plan.get('sounds', []),
              'exp': {'tone': tone, 'look': f'{look[0]} #{look[1] + 1}', 'topic': plan['topic'], 'hook': plan['hook'], 'src': c['url'], 'src_x': c['x'], 'pool': pool, 'lay': lay.get('name', lay['layout']),
                      'sub_style': sub, 'cta_type': plan.get('cta_type'), 'by_analysis': bool(ap and n % 3),
                      'cta': re.split(r'(?<=[.!?])\s+', plan['tts'].strip())[-1][:120]}}
        pp = os.path.join(HERE, 'plans', f'n{n}.json')
        json.dump(ep, open(pp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        edit.main(pp)
        os.chdir(HERE)
        item = {'id': str(n), 'at': next_slot(st, fresh).isoformat(), 'video': os.path.join(HERE, 'out', f'n{n}.mp4'), 'src': c['url'],
                'author': c['author'], 'topic': plan['topic'], 'yt_title': plan['yt_title'], 'caption': plan['caption'],
                'tt_caption': plan.get('tt_caption') or plan['caption'], 'ig_caption': plan.get('ig_caption') or plan['caption'],
                'tg_post': plan['tg_post'], 'exp': ep['exp'], 'made': dt.datetime.now(MSK).isoformat(),
                'posted': {}}                            # 10.11: в Инсту снова каждый ролик (отложка всегда полная)
        if reserve:                              # в память: без времени, ставим, только если свежий не соберётся
            item['at'] = None; st.setdefault('reserve', []).append(item)
        else:
            st['items'].append(item)
        st['next_id'] = n + 1; save(st)
        os.remove(resume)
        log(f'#{n} готов → ' + ('в резерв' if reserve else item['at'] + (' (свежий)' if fresh else '')))
        return item
    raise RuntimeError('ни один кандидат не подошёл')


REPOST_SLOTS = ('13:00', '18:30')                 # перезаливы — между обычными слотами


def _repost_at(st, now):
    for k in range(10):
        for s in REPOST_SLOTS:
            h, m = map(int, s.split(':'))
            at = (now + dt.timedelta(days=k)).replace(hour=h, minute=m, second=0, microsecond=0)
            if at >= now + dt.timedelta(hours=2) and not any(x.get('at') and dt.datetime.fromisoformat(x['at']) == at for x in st['items']):
                return at
    raise RuntimeError('нет слота под перезалив')


def plan_repost(st):
    """Ролик перезаливаем туда, где его придушили: на одной площадке ≥ 500, а на другой < 5% от этого (минимум < 30).
    TikTok и «мёртвый с первого часа» (< 50 за 6 ч при живом YouTube) — тоже: по замеру 06.11 так застряли 10 из 39 роликов,
    та же тема на YouTube набирала 1–2,6 тыс. Не больше 2 в день; картинка чуть иначе (зум + цвет) и новые подписи — чтобы не сочли дублем"""
    import subprocess, stats
    from pilot_common import claude, json_from
    if CFG.get('repost_off'):                    # 11.11: 4 из 4 перезаливов — 0 везде; вместо них новый ролик в 13:00
        return
    now = dt.datetime.now(MSK)
    rr = [i for i in st['items'] if i.get('repost_of') and i['id'].endswith('r')]       # 'i' — выкладки лучших в Инсту, не считаем
    if sum(1 for i in rr if (i.get('made') or '')[:10] == str(now.date())) >= 2:
        return
    done = {i['repost_of'] for i in rr}
    items = {i['id']: i for i in st['items']}
    best = None
    for r in stats.per_video(stats._load(stats.STATS, {'days': {}}))[0]:
        i = items.get(r['id'])
        h = r['часов_в_сети']
        if not i or i.get('repost_of') or r['id'] in done or not isinstance(h, int) or h < 6:
            continue
        v = {p: r['просмотры'].get(p) for p in ('youtube', 'tiktok', 'instagram')}
        top = max((x or 0) for x in v.values())
        low = [p for p, x in v.items() if x is not None and x < max(30, top * 0.05) and i['posted'].get(p) == 'ok']
        if h < 24:                               # раньше суток — только явно мёртвый TikTok
            low = [p for p in low if p == 'tiktok' and (v['tiktok'] or 0) < 50]
        if top >= 500 and low and (best is None or top > best[0]):
            best = (top, i, low, v)
    if not best:
        return
    top, i, low, v = best
    _repost(st, i, low, v, now, 'r')


def plan_ig_best(st):
    """Инстаграм видит почти только подписчиков (110–250 на любой ролик) — туда раз в день лучший свежий ролик,
    а не все подряд: тот, что за 12–72 ч набрал больше всех на YouTube"""
    import stats
    now = dt.datetime.now(MSK)
    if any(i.get('repost_of') and i['id'].endswith('i') and (i.get('made') or '')[:10] == str(now.date()) for i in st['items']):
        return
    items = {i['id']: i for i in st['items']}
    on_ig = {i.get('repost_of') or i['id'] for i in st['items'] if i['posted'].get('instagram') == 'ok'}
    best = None
    for r in stats.per_video(stats._load(stats.STATS, {'days': {}}))[0]:
        i, h = items.get(r['id']), r['часов_в_сети']
        if not i or i.get('repost_of') or r['id'] in on_ig or not isinstance(h, int) or not 12 <= h <= 72:
            continue
        yt = r['просмотры'].get('youtube') or 0
        if yt >= CFG.get('ig_best_min_yt', 0) and (best is None or yt > best[0]):   # 10.11: порог снят — каждый день лучший свежий
            best = (yt, i)
    if best:
        _repost(st, best[1], ['instagram'], {'youtube': best[0]}, now, 'i')


def _repost(st, i, low, v, now, suffix):
    import subprocess
    from pilot_common import claude, json_from
    src, dst = i['video'], os.path.join(HERE, 'out', f"n{i['id']}{suffix}.mp4")
    if not os.path.exists(src):
        return
    at = _repost_at(st, now)
    r = {**i, 'id': f"{i['id']}{suffix}", 'repost_of': i['id'], 'at': at.isoformat(), 'made': now.isoformat(),
         'posted': {p: 'skip' for p in ('youtube', 'tiktok', 'instagram', 'telegram', 'vk', 'facebook') if p not in low}}
    if suffix == 'r':                            # перезалив; лучший в Инсту ('i') идёт туда впервые — тот же файл и подписи
        subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', src, '-vf', 'scale=iw*1.04:ih*1.04,crop=1080:1920,eq=saturation=1.06:brightness=0.01',
                        '-c:v', 'libx264', '-crf', '23', '-maxrate', '8M', '-bufsize', '16M', '-preset', 'medium',   # ≤ ~40 МБ: CDP не передаёт файлы > 50 МБ (TikTok)
                        '-c:a', 'copy', '-movflags', '+faststart', dst],
                       check=True, capture_output=True, creationflags=0x08000000)
        caps = {}
        try:                                     # новые подписи под площадки — иначе и площадка, и наша статистика путают с оригиналом
            caps = json_from(claude(f"""Перезаливаем ролик блога «Host» туда, где его придушили. Тема: {i.get('topic')}.
Старые подписи: YouTube «{i.get('yt_title')}», TikTok «{i.get('tt_caption') or i.get('caption')}», Instagram «{i.get('ig_caption') or i.get('caption')}».
Напиши НОВЫЕ, другими словами, сильнее крючок. YouTube — до 80 знаков + #shorts; TikTok — строка + вопрос зрителю + 3-5 хэштегов; Instagram — эмоция, 1-3 строки + 5-8 хэштегов.
Ответь ТОЛЬКО JSON: {{"yt_title": "...", "tt_caption": "...", "ig_caption": "..."}}""", HERE, timeout=300))
        except Exception as e:
            log('перезалив: подписи не написались —', str(e)[:80])
        r.update(video=dst, yt_title=caps.get('yt_title') or i['yt_title'] + ' 🔥',
                 tt_caption=caps.get('tt_caption') or '🔥 ' + (i.get('tt_caption') or i['caption']),
                 ig_caption=caps.get('ig_caption') or '🔥 ' + (i.get('ig_caption') or i['caption']))
    st['items'].append(r); save(st)
    log(f"{'перезалив' if suffix == 'r' else 'в Инсту лучший'} #{i['id']} ({', '.join(f'{p} {x}' for p, x in v.items())}) → {', '.join(low)} в {fmt(at)}")


def texts(item):
    tg = TG_URL
    return {'yt_desc': f"👉 Полный разбор — в телеграме: {tg}\n\n{item['caption']}\n\nОригинал: {item['src']}",   # ссылка первой строкой: в Shorts видно только начало описания
            'tt': item.get('tt_caption') or item['caption'], 'ig': (item.get('ig_caption') or item['caption']) + '\n\n🎁 Напиши «ХОЧУ» в комментариях — пришлю в директ карту нейросетей и гайды бесплатно',   # код-слово → ChatPlace → ТГ-канал
            'vk': item['caption'],          # без ссылки на ТГ: клипы с внешней ссылкой VK не показывает (у обоих каналов по 1 просмотру), 30.10
            'tg_short': f"<b>{item['topic']}</b>\n\nОригинал: {item['author']}"}


def publish(st):
    from playwright.sync_api import sync_playwright
    from pilot_common import social_ctx
    import pub_yt, pub_tt, pub_ig, pub_tg
    now = dt.datetime.now(MSK)
    todo = [i for i in st['items'] if os.path.exists(i.get('video', '')) and dt.datetime.fromisoformat(i['at']) > now - dt.timedelta(hours=3)]
    # телеграм — отложка в облаке (Cloudflare): выйдет в слот, даже если компьютер выключен
    for i in [i for i in st['items'] if CFG.get('tg_store') and os.path.exists(i.get('video', '')) and 'telegram' not in i['posted']
              and dt.datetime.fromisoformat(i['at']) > now + dt.timedelta(minutes=10)]:
        try:
            pub_tg.schedule(i['id'], i['video'], texts(i)['tg_short'], i['tg_post'], i['at'])
            i['posted']['telegram'] = 'cloud'; save(st); log(f"  TG ☁ #{i['id']} → {fmt(dt.datetime.fromisoformat(i['at']))}")
            set_status('telegram', True, f"в облачной отложке до #{i['id']}")
        except Exception as e:
            log(f"  TG ☁❌ #{i['id']}: {str(e)[:150]}"); set_status('telegram', False, f'облако: {str(e)[:70]}'); PROBLEMS.append('Телеграм: ролик не поставлен в облачную отложку'); break
    for i in todo:                               # не успели в облако (сбой) — шлём сами, пока не прошло 3 ч
        at = dt.datetime.fromisoformat(i['at'])
        if 'telegram' not in i['posted'] and at <= now:
            try:
                pub_tg.publish(i['video'], texts(i)['tg_short'], i['tg_post'])
                i['posted']['telegram'] = 'ok'; save(st); log(f"  TG ✅ #{i['id']}")
                set_status('telegram', True, f"опубликован #{i['id']}")
            except Exception as e:
                log(f"  TG ❌ #{i['id']}: {str(e)[:150]}"); set_status('telegram', False, str(e)[:80]); PROBLEMS.append('Телеграм: ролик не опубликован')
    if pub_tg.bot_ok() is False:                 # None = сеть не ответила, это не повод для тревоги
        set_status('telegram', False, 'бот не админ канала'); PROBLEMS.append('Телеграм: бот не админ канала')
    with sync_playwright() as p:
        try:
            ctx = social_ctx(p)
        except Exception as e:
            PROBLEMS.append(f'Chrome соцсетей не открылся: {e}'); return
        for plat, mod in (('youtube', pub_yt), ('tiktok', pub_tt), ('instagram', pub_ig)):
            live = CFG.get('live_slots', {}).get(plat)   # 14.11: IG/TT — только N слотов в день и сразу в эфир, без отложки
            if live is not None:
                for i in todo:
                    at = dt.datetime.fromisoformat(i['at'])
                    if plat not in i['posted'] and at <= now and at.astimezone(MSK).strftime('%H:%M') not in live:
                        i['posted'][plat] = 'skip'; save(st)
                pending = [i for i in todo if plat not in i['posted'] and dt.datetime.fromisoformat(i['at']) <= now]
                if not pending:                  # 05.12: сбой браузера в слот = ролик терялся навсегда (окно 3 ч) → догон до 48 ч, по одному за прогон
                    late = [i for i in st['items'] if plat not in i['posted'] and os.path.exists(i.get('video', ''))
                            and now - dt.timedelta(hours=48) < dt.datetime.fromisoformat(i['at']) <= now - dt.timedelta(hours=3)
                            and dt.datetime.fromisoformat(i['at']).astimezone(MSK).strftime('%H:%M') in live]
                    if late:
                        log(f"  {plat}: догоняю пропущенный #{late[0]['id']} (ещё в очереди {len(late) - 1})")
                    pending = late[:1]
            else:
                pending = [i for i in todo if plat not in i['posted'] and (plat != 'instagram' or pub_ig.SCHEDULE or dt.datetime.fromisoformat(i['at']) <= now)]
            if plat == 'tiktok' and live is None:    # TikTok ставит в отложку не дальше 10 дней — дальние дольём позже
                pending = [i for i in pending if dt.datetime.fromisoformat(i['at']) <= now + dt.timedelta(days=CFG.get('tiktok_ahead_days', 9.8))]
            pg = ctx.new_page()
            try:
                if not mod.logged_in(pg):
                    if not (ask_login(plat, pg) and mod.logged_in(pg)):
                        set_status(plat, False, 'нет входа — войдите в Chrome соцсетей'); PROBLEMS.append(f'{plat}: нет входа в аккаунт')
                        continue
                for i in pending:
                    if plat == 'tiktok':
                        pg.close(); pg = ctx.new_page()          # TikTok: новая вкладка на каждый ролик
                    when = dt.datetime.fromisoformat(i['at'])
                    try:
                        t = texts(i)
                        if plat == 'youtube': mod.upload(pg, i['video'], i['yt_title'], t['yt_desc'], when)
                        elif plat == 'tiktok': mod.upload(pg, i['video'], t['tt'], None if live is not None else when)
                        else:
                            try:                     # Instagram — своя версия с плашкой «НАПИШИ „ХОЧУ“» (воронка ChatPlace)
                                # 14.11: плашка выключена — с её появления (03.11) IG-охват упал с 1–2к до ~150 (comment-bait режет рекомендации)
                                vid = i['video']
                                if CFG.get('ig_badge', False):
                                    import ig_cta; vid = ig_cta.make(i['video'])
                            except Exception as e:
                                log(f"  IG плашка «ХОЧУ» не собралась (#{i['id']}): {str(e)[:100]}"); vid = i['video']
                            mod.upload(pg, vid, t['ig'], when if (pub_ig.SCHEDULE and live is None) else None)
                        i['posted'][plat] = 'ok'; save(st); log(f"  {plat} ✅ #{i['id']} → {fmt(when)}")
                    except Exception as e:
                        log(f"  {plat} ❌ #{i['id']}: {str(e)[:150]}"); snap(pg, f"{plat}_n{i['id']}"); PROBLEMS.append(f'{plat}: ролик #{i["id"]} не выставился')
                        set_status(plat, False, f'сбой: {str(e)[:70]}'); break
                else:
                    future = sum(1 for i in st['items'] if plat in i['posted'] and dt.datetime.fromisoformat(i['at']) > now)
                    set_status(plat, True, f'вход есть, впереди выставлено: {future}')
            finally:
                try: pg.close()
                except Exception: pass
        publish_vk(p, st, todo, now)


PIN_FROM = dt.datetime(2026, 10, 30, 11, 0, tzinfo=MSK)    # раньше вышедшие — без закреплённого комментария
PIN_TEXT = '👉 Полный разбор — в телеграме: ' + TG_URL


def _pin_text(i):
    """14.11: тип концовки «слово в комменты» — в закрепе сам ответ из plan['pin'], иначе обычная ссылка на ТГ"""
    try:
        t = (json.load(open(os.path.join(HERE, 'work', f"n{i['id']}", 'plan.json'), encoding='utf-8')).get('pin') or '').strip()
    except (OSError, ValueError):
        t = ''
    if not t: return PIN_TEXT
    return t if 't.me/' in t else t + '\n👉 Подробно — ' + TG_URL


def pin_comments(st):
    """Под вышедшим роликом на YouTube — закреплённый комментарий со ссылкой на ТГ (пока ролик в отложке, комментировать нельзя)"""
    import subprocess, pub_yt
    from playwright.sync_api import sync_playwright
    from pilot_common import social_ctx
    now = dt.datetime.now(MSK)
    todo = [i for i in st['items'] if i['posted'].get('youtube') == 'ok' and not i.get('yt_pin') and i.get('pin_tries', 0) < 3
            and PIN_FROM <= dt.datetime.fromisoformat(i['at']) < now - dt.timedelta(minutes=10)]
    if not todo: return
    out = subprocess.run([sys.executable, '-m', 'yt_dlp', '--flat-playlist', '-I', '1:20', '--print', '%(id)s\t%(title)s',
                          f'https://www.youtube.com/channel/{pub_yt.CH}/shorts'], capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=120,
                         env={**os.environ, 'PYTHONIOENCODING': 'utf-8', 'PYTHONUTF8': '1'}).stdout or ''   # без этого yt-dlp пишет в cp1251 → чтение падает
    ids = {t.strip(): v for v, _, t in (l.partition('\t') for l in out.splitlines()) if t}
    with sync_playwright() as p:
        pg = social_ctx(p).new_page()
        try:
            for i in todo:
                vid = ids.get(i['yt_title'][:100].strip())
                if not vid: continue                 # ещё не в списке канала — в следующий раз
                try:
                    pub_yt.pin_comment(pg, vid, _pin_text(i)); i['yt_pin'] = vid; log(f"  YT 📌 #{i['id']} комментарий со ссылкой на ТГ")
                except Exception as e:
                    i['pin_tries'] = i.get('pin_tries', 0) + 1; log(f"  YT 📌❌ #{i['id']}: {str(e)[:120]}")
                save(st)
        finally:
            pg.close()


def publish_vk(p, st, todo, now):
    """VK Клипы — сообщество «Host • AI channel», вход в ВК только в Chrome VideoRils (:9334); то же время, что у остальных"""
    return                                       # 2026-11-03 владелец: ВК Host удалён (0 охвата, мог душить клипы VideoRils на том же входе)
    from pilot_common import heygen_ctx
    import pub_vk
    pending = [i for i in todo if 'vk' not in i['posted'] and dt.datetime.fromisoformat(i['at']) <= now + dt.timedelta(days=CFG.get('vk_ahead_days', 25))]
    if not pending:
        return
    try:
        ctx = heygen_ctx(p)
    except Exception as e:
        PROBLEMS.append(f'Chrome VideoRils (ВК) не открылся: {e}'); return
    pg = ctx.new_page()
    try:
        if not pub_vk.logged_in(pg):
            set_status('vk', False, 'нет входа в ВК (Chrome VideoRils)'); PROBLEMS.append('vk: нет входа в аккаунт'); return
        for i in pending:
            when = dt.datetime.fromisoformat(i['at'])
            soon = when < now + dt.timedelta(minutes=20)        # время уже подошло — публикуем сразу
            try:
                pub_vk.upload(pg, i['video'], texts(i)['vk'], None if soon else when, log=log)
                i['posted']['vk'] = 'ok'; save(st); log(f"  vk ✅ #{i['id']} → {'сразу' if soon else fmt(when)}")
            except Exception as e:
                log(f"  vk ❌ #{i['id']}: {str(e)[:150]}"); snap(pg, f"vk_n{i['id']}"); PROBLEMS.append(f'vk: ролик #{i["id"]} не выставился')
                set_status('vk', False, f'сбой: {str(e)[:70]}'); break
        else:
            set_status('vk', True, 'вход есть')
    finally:
        try: pg.close()
        except Exception: pass


def login_watch():
    """Слетел вход на площадке (VideoRils или Host) — окно посередине экрана. Повтор не чаще раза в 6 ч, пока не войдут"""
    import logins
    names = {'youtube': 'YouTube', 'tiktok': 'TikTok', 'instagram': 'Instagram', 'vk': 'VK', 'facebook': 'Facebook'}
    try:
        res = logins.check()
    except Exception as e:
        log('проверка входа: сбой —', str(e)[:100]); return
    lost = [f"{'VideoRils' if proj == 'vr' else 'Host'}: {names[pl]}" for proj, d in res.items() if d for pl, ok in d.items() if not ok]
    f = os.path.join(HERE, 'login_alert.json')
    prev = json.load(open(f, encoding='utf-8')) if os.path.exists(f) else {}
    if not lost:
        if prev:
            os.remove(f)
        return
    now = dt.datetime.now(MSK)
    old = dt.datetime.fromisoformat(prev['at']) if prev.get('at') else None
    if set(lost) != set(prev.get('lost', [])) or not old or now - old > dt.timedelta(hours=6):
        log('нет входа:', ', '.join(lost))
        notify('Слетел вход в аккаунт:\n\n' + '\n'.join('• ' + x for x in lost)
               + '\n\nОткройте этот сайт в рабочем Chrome и войдите заново '
               '(VideoRils — окно с HeyGen, Host — окно с ChatPlace). Пока входа нет, ролики туда не выставятся.')
        json.dump({'lost': lost, 'at': now.isoformat()}, open(f, 'w', encoding='utf-8'), ensure_ascii=False)


def heygen_credits():
    """Остаток кредитов HeyGen — в окно программы (сколько ещё роликов хватит)"""
    import hg_make
    try:
        c = hg_make.credits()
    except Exception as e:
        log('HeyGen: кредиты не прочитаны:', str(e)[:80]); c = None
    if c in (None, 'ok', 'login'):                 # не смогли проверить — так и пишем, старое число за текущее не выдаём
        try:
            prev = json.load(open(os.path.join(HERE, 'pilot_status.json'), encoding='utf-8')).get('heygen_credits', {})
        except (OSError, ValueError):
            prev = {}
        t = prev.get('text', '')
        last = re.search(r'\(последний раз [^)]*\)', t)                       # уже не смогли раньше — дату успешной проверки не трогаем
        if not last and re.match(r'осталось \d+', t):
            last = re.match(r'осталось \d+', t); last = f'(последний раз {last.group(0)} — {prev.get("at")})'
        else:
            last = last.group(0) if last else ''
        why = 'нет входа в HeyGen' if c == 'login' else 'не могу проверить остаток'
        set_status('heygen_credits', False, f'{why} {last}'.strip()); return
    left = int(re.sub(r'\D', '', c))
    per = CFG.get('credits_per_video', 6)
    set_status('heygen_credits', left >= 15 * per, f'осталось {left} (≈{left // per} роликов)')
    log('HeyGen: кредитов осталось', left)
    try:                                           # хватит ли до сброса 25-го: реальная цена ролика × план слотов
        ok, txt, alarm = heygen_budget.update(left)
        set_status('heygen_budget', ok, txt); log('HeyGen бюджет:', txt)
        if alarm: PROBLEMS.append(alarm)
    except Exception as e:
        log('HeyGen бюджет: сбой —', str(e)[:120])


def fmt(t):
    return t.astimezone(MSK).strftime('%d.%m %H:%M')


def clean_c():
    """18.11: авточистка C (разрешено владельцем): кэши npm/обновлений Claude, дампы сбоев, temp старше суток, корзина.
    Рабочий claude.exe и пользовательские файлы не трогаем."""
    import glob, shutil, subprocess
    U = os.path.expanduser('~'); before = shutil.disk_usage('C:\\').free
    stage = glob.glob(os.path.join(U, r'AppData\Roaming\npm\node_modules\@anthropic-ai\.claude-code-*'))
    try:                                         # staging = прошлая рабочая версия; удаляем только если текущий Claude запускается
        claude_ok = subprocess.run(['cmd', '/c', 'claude', '--version'], capture_output=True, timeout=60).returncode == 0
    except Exception:
        claude_ok = False
    for p in [os.path.join(U, r'AppData\Local\npm-cache'), os.path.join(U, r'AppData\Local\CrashDumps'),
              os.path.join(U, r'.cache\hyperframes'), os.path.join(U, r'.claude\downloads')] + (stage if claude_ok else []):
        shutil.rmtree(p, ignore_errors=True)
    tmp = os.environ.get('TEMP', os.path.join(U, r'AppData\Local\Temp'))
    for p in glob.glob(os.path.join(tmp, '*')):
        try:
            if time.time() - os.path.getmtime(p) > 86400:
                shutil.rmtree(p, ignore_errors=True) if os.path.isdir(p) else os.remove(p)
        except OSError:
            pass
    try:
        subprocess.run(['powershell', '-NoProfile', '-Command', 'Clear-RecycleBin -DriveLetter C -Force -ErrorAction SilentlyContinue'], timeout=120)
    except Exception:
        pass
    return (shutil.disk_usage('C:\\').free - before) / 2**30


def main():
    global NOMAKE
    NOMAKE = '--no-make' in sys.argv or CFG.get('heygen_off')   # 27.11: HeyGen без оплаты — не собираем, только выкладка/резерв/статистика
    lockf = open(os.path.join(HERE, 'pilot.lock'), 'w')
    got = False
    for _ in range(CFG.get('lock_wait_min', 25)):   # 15.11: EN (:40) держит замок >30 мин — ждём, а не теряем слот на час
        try:
            msvcrt.locking(lockf.fileno(), msvcrt.LK_NBLCK, 1); got = True; break
        except OSError:
            time.sleep(60)
    try:
        if not got: raise OSError('busy')
    except OSError:                              # 15.11: замок держали 18 ч молча — теперь пишем, кто держит, и зовём человека
        pf = os.path.join(HERE, 'pilot.lock.pid')
        try:
            pid, since = open(pf, encoding='utf-8').read().split()[:2]
            age = (time.time() - float(since)) / 60
        except Exception:
            pid, age = '?', 0
        log(f'пропуск: замок занят (pid {pid}, {age:.0f} мин)')
        if age > CFG.get('run_max_min', 150) + 30:
            try:
                last = float(open(pf + '.alert').read()) if os.path.exists(pf + '.alert') else 0
                if time.time() - last > 6 * 3600:
                    notify(f'Автопилот Host не запускается {age / 60:.1f} ч: замок держит процесс {pid}. Закройте его или перезагрузите ПК.')
                    open(pf + '.alert', 'w').write(str(time.time()))
            except Exception:
                pass
        print('уже работает'); return
    try:
        open(os.path.join(HERE, 'pilot.lock.pid'), 'w', encoding='utf-8').write(f'{os.getpid()} {time.time()}')
    except OSError:
        pass
    log('=== запуск ===')
    import threading                             # 06.11: статистика удержания повисла в браузере на 9 ч и держала замок — EN и все слоты стояли
    def _watchdog():
        log(f"сбой ❌ прогон идёт дольше {CFG.get('run_max_min', 150)} мин — завис, снимаю (следующий запуск через час)")
        try:
            notify('Автопилот Host завис и был перезапущен — см. журнал')
        finally:
            os._exit(3)
    wd = threading.Timer(CFG.get('run_max_min', 150) * 60, _watchdog); wd.daemon = True; wd.start()
    st = load()
    if not st.get('ig_unskip_1110'):             # 10.11: вернуть в Инсту будущие ролики, помеченные «только лучшие»
        _now = dt.datetime.now(MSK)
        for _i in st['items']:
            if _i['posted'].get('instagram') == 'skip' and not _i.get('repost_of') and _i.get('at') and dt.datetime.fromisoformat(_i['at']) > _now + dt.timedelta(minutes=30):
                del _i['posted']['instagram']
        st['ig_unskip_1110'] = True; save(st)
    try:
        now = dt.datetime.now(MSK)
        ready = [i for i in st['items'] if dt.datetime.fromisoformat(i['at']) > now and not is_fresh(i) and not i.get('repost_of')]   # запас — без свежего слота и перезаливов
        builds = 0
        if CFG.get('fresh_slot') and ('--no-make' not in sys.argv):   # свежий вечерний: собираем, когда до него ≤ fresh_ahead_hours
            t = next_slot(st, fresh=True)
            if t - now <= dt.timedelta(hours=CFG.get('fresh_ahead_hours', 30)) and not NOMAKE:   # 27.11: без HeyGen — сразу к резерву
                try:
                    make_one(st, fresh=True); builds += 1
                except Exception as e:
                    log('свежий ❌', traceback.format_exc()[-600:]); PROBLEMS.append(f'Свежий ролик не собрался: {str(e)[:100]}')
            t = next_slot(st, fresh=True)             # свежего нет, а до вечера ≤ reserve_hours — ставим ролик из резерва
            if t - now <= dt.timedelta(hours=CFG.get('reserve_hours', 3)) and st.get('reserve'):
                r = st['reserve'].pop(0); r['at'] = t.isoformat(); r['from_reserve'] = True
                st['items'].append(r); save(st)
                log(f"#{r['id']} из резерва → {fmt(t)} (свежий не успел)")
        today = sum(1 for i in st['items'] + st.get('reserve', []) if (i.get('made') or '')[:10] == str(now.date()) and not i.get('repost_of'))   # залетевшие появляются каждый день — запас набираем постепенно
        while (len(st.get('reserve', [])) < CFG.get('reserve', 0) and builds < CFG.get('builds_per_run', 2)
               and today + builds < heygen_budget.cap('builds_per_day') and not NOMAKE):
            try:
                make_one(st, reserve=True); builds += 1
            except Exception as e:
                log('резерв ❌', traceback.format_exc()[-600:]); PROBLEMS.append(f'Резервный ролик не собрался: {str(e)[:100]}'); break
        while (len(ready) < CFG['ready_ahead'] and builds < CFG.get('builds_per_run', 2) and today + builds < heygen_budget.cap('builds_per_day')
               and not NOMAKE):
            try:
                ready.append(make_one(st)); builds += 1
            except Exception as e:
                log('сборка ❌', traceback.format_exc()[-600:]); PROBLEMS.append(f'Ролик не собрался: {str(e)[:100]}'); break
        try:
            plan_repost(st)                      # хит, придушенный на одной площадке, — перезалив туда
        except Exception as e:
            log('перезалив ❌', str(e)[:150])
        try:
            pass                                 # 10.11: «только лучшие» выключено — каждый ролик идёт в Инсту сам
        except Exception as e:
            log('Инста-лучший ❌', str(e)[:150])
        if '--no-publish' not in sys.argv:
            publish(st)
            try:
                pin_comments(st)
            except Exception as e:
                log('закреп ❌', str(e)[:150])
            try:                                 # то же для VideoRils (свой автопилот, свой lock; занят — следующий час)
                import subprocess
                subprocess.run([sys.executable, '-X', 'utf8', 'autopilot.py', 'pin'], cwd=cfg_path('sister_autopilot_dir'), timeout=900,
                               capture_output=True, creationflags=0x08000000)
            except Exception as e:
                log('закреп VideoRils ❌', str(e)[:150])
        if not CFG.get('heygen_off'): heygen_credits()
        login_watch()
        try:
            import stats; stats.run()            # воронка в цифрах (раз в 3 ч) + разбор дня от Claude (раз в сутки)
        except Exception as e:
            log('статистика: сбой —', str(e)[:120])
        try:
            t = stats.trend_watch()              # 14.11: сторож просадок охвата (окно, если −40% к прошлой неделе)
            log('тренд охвата: ' + ', '.join(f"{p} {x['cur']}/{x['base']} ({-x['drop']:+d}%)" for p, x in t.items()))
        except Exception as e:
            log('тренд: сбой —', str(e)[:120])
        try:                                     # 23.11 (владелец): выпущенные ролики не нужны — их видео удаляем (json остаются)
            import cleanup; cleanup.clean_published(log=log)
        except Exception as e:
            log('чистка выпущенных: сбой —', str(e)[:120])
        import shutil                            # 14.11: C забивался в 0 (12–13.11) → Claude падал, сценарии писал Groq
        free_c = shutil.disk_usage('C:\\').free / 2**30
        if free_c < 3:                           # 18.11: сначала чистим сами (владелец разрешил чистку C), окно — только если не помогло
            freed = clean_c()
            free_c = shutil.disk_usage('C:\\').free / 2**30
            log(f'диск C: авточистка {freed:.2f} ГБ → свободно {free_c:.1f} ГБ')
        if free_c < 3:
            PROBLEMS.append(f'диск C почти полный: свободно {free_c:.1f} ГБ — Claude и Chrome начнут сбоить')
    except Exception:
        log('сбой ❌', traceback.format_exc()[-800:]); PROBLEMS.append('сбой автопилота — см. журнал')
    if PROBLEMS:
        log('ПРОБЛЕМЫ: ' + ' | '.join(PROBLEMS))
        persistent = problems_to_notify(PROBLEMS)         # 10.11: разовые сбои (проходят сами через час) — без окна
        if persistent:
            notify('Автопилот Host — не проходит 3 запуска подряд:\n\n' + '\n'.join('• ' + x for x in persistent))
    else:
        problems_to_notify([])
    try:
        import tabs; tabs.tidy_after(tabs.VR_LOCK, (CFG['heygen_cdp'], CFG['social_cdp'], CFG.get('en_cdp', 9336)))
    except Exception:
        pass
    log('=== готово ===')


if __name__ == '__main__':
    main()
