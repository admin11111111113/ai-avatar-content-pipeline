# 25.11: кредиты HeyGen сгорают при продлении подписки — тратим остаток на запас аватар-роликов.
# Только сценарий + HeyGen (быстро, ~3 мин/ролик); монтаж потом: python bank.py edit  (кредиты не нужны).
# Ролики лежат в pilot_state.json → "bank" (сырьё in/nN.mp4 + plans/nN.json). Держит pilot.lock, пока работает.
import os, sys, json, time, msvcrt, traceback
HERE = os.path.dirname(os.path.abspath(__file__)); os.chdir(HERE); sys.path.insert(0, HERE)
import pilot, edit, hg_make
from pilot_common import log

WIDEN = [(240, 0.2), (400, 0.1), (800, 0.03), (2000, 0.01)]   # (дней, доля порога просмотров) — ступени расширения
MIN_LEFT = 6                                     # меньше — ролик не влезет


def left():
    try:
        v = hg_make.credits()
        return int(str(v).replace(' ', '')) if str(v).replace(' ', '').isdigit() else None
    except Exception as e:
        log('банк: кредиты не прочитаны', e); return None


def _memo_candidates():
    """Поиск кандидатов идёт ~18 мин — найденных хватает на несколько роликов: берём из кэша, пока есть неиспользованные"""
    import find_viral
    real, cache = find_viral.candidates, {}
    def cands(used, pool=None, **kw):
        k = str(pool) + str(len(find_viral.EXTRA_STAGES))
        if find_viral.EXTRA_STAGES: kw['n'] = max(kw.get('n', 8), 20)
        left_ = [c for c in cache.get(k, []) if c['id'] not in used]
        if not left_:
            cache[k] = real(used, pool=pool, **kw); left_ = list(cache[k])
        return left_
    find_viral.candidates = cands


def make_bank():
    _memo_candidates()
    real_edit = edit.main
    edit.main = lambda pp: None                  # монтаж откладываем
    n_ok, fails = 0, 0
    try:
        while True:
            c = left()
            log(f'банк: кредитов {c}, сделано {n_ok}')
            if c is not None and c < MIN_LEFT: break
            if os.path.exists(os.path.join(HERE, 'BANK_STOP')): break
            st = pilot.load()
            try:
                it = pilot.make_one(st, reserve=True)
            except Exception as e:
                fails += 1; log('банк ❌', traceback.format_exc()[-500:])
                # 27.11 (владелец): кредиты НЕ терять. Темы кончились — расширяем поиск (старше, меньше просмотров), а не сдаёмся
                import find_viral
                if 'кандидат' in str(e) and len(find_viral.EXTRA_STAGES) < len(WIDEN):
                    find_viral.EXTRA_STAGES.append(WIDEN[len(find_viral.EXTRA_STAGES)]); fails = 0
                    log('банк: темы кончились — расширяю поиск до', find_viral.EXTRA_STAGES[-1]); continue
                if fails >= 6:
                    pilot.notify(f'Банк HeyGen остановился, кредитов осталось {c}: {str(e)[:120]}') if hasattr(pilot, 'notify') else None
                    break
                time.sleep(60); continue
            st = pilot.load()
            st['reserve'] = [x for x in st['reserve'] if x['id'] != it['id']]
            it['plan'] = f"plans/n{it['id']}.json"; it['needs_edit'] = True
            st.setdefault('bank', []).append(it); pilot.save(st)
            n_ok += 1; fails = 0
            log(f"банк ✓ #{it['id']} (всего в банке {len(st['bank'])})")
    finally:
        edit.main = real_edit
    log(f'банк: готово, сырьё {n_ok} шт.')


def edit_bank(limit=999):
    st = pilot.load()
    for it in [x for x in st.get('bank', []) if x.get('needs_edit')][:limit]:
        try:
            edit.main(os.path.join(HERE, it['plan'])); os.chdir(HERE)
            st = pilot.load()
            for x in st['bank']:
                if x['id'] == it['id']: x['needs_edit'] = False
            pilot.save(st); log(f"банк: смонтирован #{it['id']}")
        except Exception as e:
            os.chdir(HERE); log(f"банк: монтаж #{it['id']} ❌ {e}")


if __name__ == '__main__':
    lockf = open(os.path.join(HERE, 'pilot.lock'), 'w')
    for _ in range(40):
        try:
            msvcrt.locking(lockf.fileno(), msvcrt.LK_NBLCK, 1); break
        except OSError:
            time.sleep(60)
    else:
        print('замок занят'); sys.exit(1)
    open(os.path.join(HERE, 'pilot.lock.pid'), 'w').write(f'{os.getpid()} {time.time()}')
    if len(sys.argv) > 1 and sys.argv[1] == 'edit':
        edit_bank(int(sys.argv[2]) if len(sys.argv) > 2 else 999)
    else:
        make_bank()
