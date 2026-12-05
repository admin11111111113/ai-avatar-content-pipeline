# Замер статистики по кнопке в панели: ждёт, пока автопилоты отпустят браузеры, и снимает свежие цифры.
# Ход — в measure_status.json (панель показывает его на кнопке).
import os, sys, json, time, msvcrt, datetime as dt

HERE = os.path.dirname(os.path.abspath(__file__))
from config import path as cfg_path
VR_LOCK = os.path.join(cfg_path('sister_autopilot_dir'), 'autopilot.lock')   # замок соседнего автопилота (тот же Chrome)
NA_LOCK = os.path.join(HERE, 'pilot.lock')
STATUS = os.path.join(HERE, 'measure_status.json')


def status(state, **kw):
    json.dump({'state': state, 'at': dt.datetime.now().isoformat(timespec='seconds'), 'pid': os.getpid(), **kw},
              open(STATUS, 'w', encoding='utf-8'), ensure_ascii=False)


def grab(path):
    """Занять lock-файл автопилота; занят — None"""
    f = open(path, 'a')
    try:
        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1); return f
    except OSError:
        f.close(); return None


def busy(path):
    f = grab(path)
    if f is None: return True
    msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1); f.close(); return False


def main():
    deadline = time.time() + 40 * 60
    while True:                                  # автопилот грузит ролики в тот же Chrome — вдвоём ломают друг другу загрузку
        na = grab(NA_LOCK)                       # Host держим всё время замера (её часовой прогон просто пропустит час)
        if na and not busy(VR_LOCK):
            break
        if na: msvcrt.locking(na.fileno(), msvcrt.LK_UNLCK, 1); na.close()
        if time.time() > deadline:
            status('err', msg='автопилот так и не освободил браузер'); return
        status('wait', msg='жду, пока автопилот доделает'); time.sleep(20)
    status('run', msg='замеряю', pct=0)
    try:
        sys.path.insert(0, HERE); os.chdir(HERE)
        import stats, inspect
        total = inspect.getsource(stats.collect).count('_try(') or 1   # шагов в замере — для процентов на кнопке
        done, orig = [0], stats._try
        def step(name, fn, *a):
            try:
                return orig(name, fn, *a)
            finally:
                done[0] += 1
                status('run', msg='замеряю', pct=min(99, done[0] * 100 // total))
        stats._try = step
        stats.collect()
        status('done')
        import tabs; tabs.tidy_after(tabs.VR_LOCK, (9334, 9335, 9336))
    except Exception as e:
        status('err', msg=str(e)[:120])


if __name__ == '__main__':
    main()
