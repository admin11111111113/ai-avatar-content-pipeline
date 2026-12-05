# Редактор сценариев Host (11.11): то, что работает у топовых скилов для Reels/Shorts, переложенное на русский и на НАШИ цифры.
#  1) тип первой фразы выбирается по реальному удержанию её прошлых роликов («не пролистали» в YouTube Студии, retention.json)
#  2) оценка первой фразы (конкретика, цифра, контраст, длина, без штампов)
#  3) чистка от ИИ-штампов и невидимых символов
#  4) разметка по секундам: хук ≤3 с, фраза ≤4–5 с, разгадка до 15-й секунды
#  5) уроки из своей статистики: лучшие/худшие первые фразы прямо в задание сценаристу
import glob, json, math, os, random, re
HERE = os.path.dirname(os.path.abspath(__file__))   # без pilot_common: модуль берёт и автопилот VideoRils

WPS = 2.5                     # слов в секунду у озвучки Host (57 слов ≈ 22 с)

# Новые типы хука из 26 формул ig-reel/yt-script — на русском, под жанр «разбор чужого ролика». Данных по ним ещё нет → получают шанс.
NEW_HOOKS = [
    'провал-рекорд: «сорок семь роликов по триста просмотров, сорок восьмой — четыре миллиона. Разница одна»',
    'сжатие времени: «на это уходил день. У них — двадцать секунд»',
    'никто не говорит: «никто не скажет тебе, что этот ролик держится на одной детали»',
    'забирай приём: «забирай этот приём — он принёс им N миллионов» (сразу называешь приём)',
    'список с любимчиком: «три приёма в этом ролике. Третий не делает никто»',
    'кто кого: «X против Y — и разница в N раз» (две версии/два автора/до и после)',
    'холодное демо: первая фраза описывает действие в кадре прямо сейчас («смотри на его левую руку»)',
    'обращение к нише: «если у тебя меньше тысячи подписчиков — смотри, что сделала эта бабушка»',
    'чужой результат: «один парень набрал N миллионов за одну ночь. Вот как»',
    'цена ошибки: «одна секунда в начале стоила им N миллионов просмотров»',
]

PRIOR, PRIOR_N = 58.0, 2      # средний «не пролистали» у Host ≈ 55–60 %; новый тип стартует с ним (шанс на пробу)

SLOP = ['давайте разберёмся', 'давайте разберемся', 'важно отметить', 'стоит отметить', 'в современном мире', 'не секрет, что',
        'погрузимся', 'в заключение', 'подводя итог', 'является', 'данный ', 'данная ', 'данное ', 'уникальн', 'потрясающ',
        'невероятн', 'это меняет всё', 'это меняет все', 'настоящий шедевр', 'в мире, где', 'ни для кого не секрет',
        'безусловно', 'по сути дела', 'играет ключевую роль', 'ключевую роль', 'на самом деле это', 'итак,', 'друзья',
        'всем привет', 'привет', 'в этом видео', 'сегодня я расскажу', 'сегодня мы',
        # штампы её слабых роликов (см. ГОЛОС HOST в write_plan.RULES)
        'у тебя три секунды', 'я бы пролистала', 'посмотрела это трижды', 'у меня мурашки', 'согласно протоколу',
        'включаем детектива', 'я собрала улики', 'подпишись — разбираю такие каждый день']
INVIS = re.compile('[​-‏⁠-⁤﻿­‪-‮\U000e0000-\U000e007f]')

NUMW = re.compile(r'\d|миллион|миллиард|тысяч|сот\b|сто\b|двест|трист|десят|двадцат|тридцат|сорок|пятьдесят|шестьдесят|'
                  r'семьдесят|восемьдесят|девяност|один\b|одна\b|одну\b|два\b|две\b|три\b|четыре|пять|шест|семь|восемь|девять|'
                  r'процент|раз\b|час|секунд|минут|дн(ей|я)\b|рубл|доллар', re.I)


def slop_in(low):
    return [st for st in SLOP if re.search(r'(?<![а-яёa-z])' + re.escape(st.strip()), low)]


def hook_of(ss):
    """Хук = первые фразы, пока не наберётся 4 слова («Стоп. Этот кот…» — короткий удар + деталь считаются вместе)"""
    out = []
    for s in ss:
        out.append(s)
        if len(' '.join(out).split()) >= 4:
            break
    return ' '.join(out)


def sentences(t):
    return [s for s in re.split(r'(?<=[.!?…])\s+', (t or '').strip()) if s]


def _key(s):
    return re.sub(r'\W+', '', (s or '').lower())[:25]


def own_hooks():
    """[(не_пролистали_%, тип_хука, первая_фраза)] по роликам Host, где YouTube Студия уже отдала удержание"""
    try:
        db = json.load(open(os.path.join(HERE, 'retention.json'), encoding='utf-8'))
    except (OSError, ValueError):
        return []
    plans = {}
    for f in glob.glob(os.path.join(HERE, 'work', 'n*', 'plan.json')):
        try:
            p = json.load(open(f, encoding='utf-8'))
            plans[_key(p.get('yt_title'))] = p
        except (OSError, ValueError):
            pass
    out = []
    for k, v in db.items():
        if v.get('p') == 'na' and k.startswith('yt:') and v.get('stayed_pct') is not None:
            p = plans.get(_key(v.get('title')))
            if p and p.get('tts'):
                out.append((v['stayed_pct'], (p.get('moves') or {}).get('hook', ''), (sentences(p['tts']) or [''])[0]))
    return out


def hook_type_scores(data=None):
    """тип хука → (оценка, сколько роликов). Оценка = среднее «не пролистали», сглаженное к PRIOR"""
    import moves
    data = own_hooks() if data is None else data
    agg = {}
    for st, h, _ in data:
        if h:
            a = agg.setdefault(h, [0.0, 0]); a[0] += st; a[1] += 1
    out = {}
    for h in list(moves.HOOKS) + NEW_HOOKS:
        s, n = agg.get(h, (0.0, 0))
        out[h] = ((s + PRIOR * PRIOR_N) / (n + PRIOR_N), n)
    return out


def pick_hook(recent_hooks, seed):
    """Тип первой фразы: чаще те, что у Host держат зрителя; провальные (≥2 ролика и <45 %) — не берём; последние 8 не повторяем"""
    sc = hook_type_scores()
    pool = [(h, s) for h, (s, n) in sc.items() if h not in recent_hooks and not (n >= 2 and s < 45)] or list((h, s) for h, (s, _) in sc.items())
    rnd = random.Random(f'{seed}-hook')
    w = [math.exp((s - PRIOR) / 5) for _, s in pool]
    return rnd.choices([h for h, _ in pool], weights=w)[0]


def lessons(data=None, k=5):
    """Блок в задание: какие первые фразы у Host держали, какие нет — по реальным цифрам"""
    data = sorted(own_hooks() if data is None else data, reverse=True)
    if len(data) < 10:
        return ''
    best = '\n'.join(f'  {st:.0f}% — «{f[:110]}»' for st, _, f in data[:k])
    worst = '\n'.join(f'  {st:.0f}% — «{f[:110]}»' for st, _, f in data[-k:])
    return ('\nУДЕРЖАНИЕ ЕЁ ПРОШЛЫХ РОЛИКОВ (YouTube: сколько % НЕ пролистали на первых секундах; среднее ≈ '
            f'{sum(d[0] for d in data) / len(data):.0f}%). Учись на ПРИЁМЕ, фразы не копируй:\n'
            f'Держали лучше всех:\n{best}\nЛистали сразу:\n{worst}\n'
            'Вывод из этих цифр: сильнее всего держит конкретная сцена/деталь из кадра или снятие подозрения («это не ИИ»); '
            'проваливаются общие вопросы, «почему ролик набрал…», штампы-эмоции и длинные первые фразы.\n')


def titles_retention(project, k=5):
    """Для VideoRils ('vr'): лучшие/худшие заголовки по «не пролистали» в YouTube — блок в задание сценаристу"""
    try:
        db = json.load(open(os.path.join(HERE, 'retention.json'), encoding='utf-8'))
    except (OSError, ValueError):
        return ''
    d = sorted(((v['stayed_pct'], re.sub(r'\s*#\w+', '', v.get('title', '')).strip()) for kk, v in db.items()
                if v.get('p') == project and kk.startswith('yt:') and v.get('stayed_pct') is not None), reverse=True)
    if len(d) < 10:
        return ''
    f = lambda xs: '\n'.join(f'  {st:.0f}% — «{t[:90]}»' for st, t in xs)
    return (f'\nУДЕРЖАНИЕ НАШИХ РОЛИКОВ (YouTube: % зрителей, НЕ пролиставших на первых секундах; среднее ≈ {sum(x[0] for x in d) / len(d):.0f}%). '
            f'Бери ПРИЁМ лучших, избегай ошибок худших, темы не копируй:\nДержали:\n{f(d[:k])}\nЛистали сразу:\n{f(d[-k:])}\n')


def review_scenes(v):
    """VideoRils: замечания к сценарию из сцен (первая сцена = хук)"""
    sc = v.get('scenes') or []
    if not sc:
        return []
    issues = []
    first = sentences(sc[0].get('t', ''))
    hk = hook_of(first)
    hs, why = score_hook(hk)
    if hs < 50:
        issues.append(f'первая сцена-хук «{hk}» слабая ({hs}/100): ' + '; '.join(why))
    if first and len(first[0].split()) > 11:
        issues.append(f'первая фраза {len(first[0].split())} слов — хук должен звучать до 4 с (до 10 слов)')
    found = slop_in(' '.join(s.get('t', '') for s in sc).lower())
    if found:
        issues.append('канцелярит/штампы ИИ (звучит как бот, перепиши живыми словами): ' + ', '.join(f'«{x.strip()}»' for x in found))
    long_ = [s['t'] for s in sc if any(len(x.split()) > 14 for x in sentences(s.get('t', '')))]
    if long_:
        issues.append('длинные фразы (>14 слов — зритель теряет нить): ' + ' | '.join(f'«{x[:60]}»' for x in long_[:3]))
    return issues


COMMON_START = {'почему', 'как', 'что', 'какой', 'какая', 'кто', 'где', 'когда', 'это', 'этот', 'эта', 'эти', 'вы', 'ты', 'я', 'мы',
                'если', 'все', 'никто', 'можно', 'не', 'стоп', 'больше', 'меньше', 'сколько', 'у', 'в', 'на', 'спорим', 'слушай',
                'мне', 'один', 'одна', 'мурашки', 'двадцать', 'сто', 'десять', 'три', 'пять'}


def score_hook(s):
    """0–100: насколько первая фраза цепляет (правила топовых хуков, переложенные на русский)"""
    low = (s or '').lower().strip()
    w = len(re.findall(r'[\w-]+', low))
    sc, why = 0, []
    if 2 <= w <= 10: sc += 30
    elif w < 2: why.append('одно слово без детали')
    elif w <= 14: sc += 15; why.append(f'длинная ({w} слов, ≤10)')
    else: why.append(f'слишком длинная ({w} слов)')
    if NUMW.search(low): sc += 20
    first = re.match(r'\W*([A-ZА-ЯЁ][\w-]+)', s or '')
    named = bool(re.search(r'\s[A-ZА-ЯЁ][a-zа-яё]{2,}', s or '') or (first and first.group(1).lower() not in COMMON_START))
    if re.search(r'\b(эт(от|а|и|о|у|ой)|вот|тут|здесь)\b', low) or named: sc += 15
    else: why.append('нет конкретного объекта («этот…», имя, предмет)')
    if named and re.search(r'[а-яё]{3,}(ет|ит|ют|ят|ется|ится|ают|яют)\b', low):
        sc += 20                                   # холодное открытие: названный герой ДЕЛАЕТ что-то прямо сейчас — уже загадка
    elif re.search(r'—|\bно\b|\bа\b|ни одного|\bбез\b|вместо|\bтолько\b|\bне\b', low): sc += 20
    else: why.append('нет контраста/загадки')
    if not low.endswith('?') or w <= 8: sc += 15
    else: why.append('длинный вопрос')
    for bad in ('почему ролик', 'как сделать', 'какой ', 'привет', 'сегодня', 'в этом видео', 'давайте', 'слушай,'):
        if low.startswith(bad) or (bad in ('в этом видео', 'давайте') and bad in low):
            sc -= 35; why.append(f'плохое начало «{bad.strip()}»')
    for st in slop_in(low)[:1]:
        sc -= 30; why.append(f'штамп «{st.strip()}»')
    return max(0, min(100, sc)), why


def clean(text):
    return INVIS.sub('', text or '')


def review(plan):
    """Проблемы сценария (пустой список — всё хорошо) + оценка хука"""
    tts = plan.get('tts', '')
    ss = sentences(tts)
    issues = []
    hk = hook_of(ss)
    hs, hwhy = score_hook(hk)
    if hs < 50:
        issues.append(f'первая фраза «{hk}» слабая ({hs}/100): ' + '; '.join(hwhy))
    if ss and len(ss[0].split()) / WPS > 4.4:
        issues.append(f'первая фраза звучит {len(ss[0].split()) / WPS:.1f} с — хук должен уложиться в 3–4 с (до 10 слов)')
    low = tts.lower()
    found = slop_in(low)
    if found:
        issues.append('штампы ИИ/слабых роликов: ' + ', '.join(f'«{f.strip()}»' for f in found))
    long_ = [s for s in ss[1:] if len(s.split()) > 12]
    if long_:
        issues.append('длинные фразы (>12 слов ≈ 5 с, зритель уходит): ' + ' | '.join(f'«{s[:70]}»' for s in long_[:3]))
    n = len(tts.split())
    if n > 70:
        issues.append(f'текст {n} слов — нужно 50–65')
    return issues, hs


def report(plan):
    """Короткая строка в лог: хук, длина, секунды"""
    ss = sentences(plan.get('tts', ''))
    hs, _ = score_hook(hook_of(ss))
    n = len(plan.get('tts', '').split())
    return f'хук {hs}/100, {n} слов ≈ {n / WPS:.0f} с, фраз {len(ss)}'


if __name__ == '__main__':                        # python script_lab.py — сводка по своим данным
    import sys
    sys.stdout.reconfigure(encoding='utf-8')
    d = own_hooks()
    print(f'роликов с удержанием: {len(d)}')
    for h, (s, n) in sorted(hook_type_scores(d).items(), key=lambda x: -x[1][0]):
        print(f'{s:5.1f}  n={n}  {h[:80]}')
    import statistics
    if len(d) > 5:
        xs = [score_hook(f)[0] for _, _, f in d]  # (в own_hooks только 1-я фраза); ys = [st for st, _, _ in d]
        print('корреляция оценка хука ↔ удержание:', round(statistics.correlation(xs, ys), 2))
    print(lessons(d))
