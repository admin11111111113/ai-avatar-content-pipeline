# Бюджет кредитов HeyGen: месячного лимита должно хватить до сброса (25-е число), но и не сгореть.
# Раз в час: остаток → история по дням → реальная цена ролика (падение баланса / собранные ролики) →
# если план слотов съест больше, чем «остаток / дней до сброса», урезаем сборки в день (cap), иначе снимаем урезание.
import json, os, math, datetime as dt
from pilot_common import CFG, HERE

F = os.path.join(HERE, 'heygen_budget.json')
WINDOW = 4                                      # дней истории для цены ролика


def _load():
    try:
        return json.load(open(F, encoding='utf-8'))
    except (OSError, ValueError):
        return {'hist': {}, 'cap': {}}


def days_to_reset(today):
    day = CFG.get('heygen_reset_day', 25)
    r = today.replace(day=day)
    if r <= today:
        r = (r.replace(day=1) + dt.timedelta(days=32)).replace(day=day)
    return (r - today).days


def _made(lo, hi):
    """Сколько роликов (RU + EN) собрано в датах (lo, hi]"""
    n = 0
    for name in ('pilot_state.json', 'en_state.json'):
        try:
            st = json.load(open(os.path.join(HERE, name), encoding='utf-8'))
        except (OSError, ValueError):
            continue
        for i in st.get('items', []) + st.get('reserve', []):
            if lo < (i.get('made') or '')[:10] <= hi:
                n += 1
    return n


def cap(key):
    """Дневной лимит сборок с учётом бюджета: min(настройка, урезание)"""
    c = _load()['cap'].get(key)
    base = CFG.get(key, 99 if key == 'builds_per_day' else 2)
    return min(base, c) if c is not None else base


def update(left):
    """→ (ok, текст для окна, сообщение-тревога или None)"""
    b = _load()
    today = dt.date.today()
    hist = {k: v for k, v in b['hist'].items() if k >= str(today - dt.timedelta(days=WINDOW))}
    hist[str(today)] = left
    days = sorted(hist)
    for k in range(len(days) - 1, 0, -1):         # баланс вырос — сброс/пополнение: старшую историю не считаем
        if hist[days[k]] > hist[days[k - 1]]:
            days = days[k:]; break
    hist = {k: hist[k] for k in days}
    first = days[0]
    drop, made = hist[first] - left, _made(first, str(today))
    cost = drop / made if made >= 3 and drop > 0 else CFG.get('credits_per_video', 6)
    plan = len(CFG['slots_msk']) + len(CFG.get('slots_en', []))
    d = days_to_reset(today)
    allow = left / d                              # без запаса: проверка ежечасная, к концу месяца сама подрежет, если пойдём с опережением
    old = dict(b.get('cap', {}))
    if plan * cost > allow * (1.0 if old else 1.05):   # гистерезис: из-за ±0.1 кр не дёргаем план (и окна-тревоги) каждый час
        n = max(1, math.floor(allow / cost))
        ru = max(1, round(n * len(CFG['slots_msk']) / plan))
        b['cap'] = {'builds_per_day': ru, 'builds_per_day_en': max(0, n - ru)}
    else:
        b['cap'] = {}
    b['hist'] = hist
    json.dump(b, open(F, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    txt = (f'осталось {left}, до сброса {d} дн. → можно {allow:.0f}/день; ролик ≈{cost:.1f} кр; '
           f'план {plan}/день ≈{plan * cost:.0f} кр')
    if b['cap']:
        txt += f" → урезано до {b['cap']['builds_per_day']} RU + {b['cap']['builds_per_day_en']} EN"
    alarm = None
    if b['cap'] != old and b['cap']:             # возврат полного плана — хорошая новость, не «ошибка» в панели (04.11)
        alarm = f"HeyGen: на полный план кредитов до сброса не хватит — урезаю. {txt}"
    return True, txt, alarm                       # урезание — штатная работа (кредитов хватит), не ошибка
