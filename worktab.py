"""01.12 владелец: «по одной вкладке для работы, не плодить новые».
Подключается из winpos (его импортируют все скрипты автопилота/Host). ctx.new_page() больше не открывает новую вкладку
каждый раз: берёт свободную служебную вкладку этого скрипта (about:blank#work-<скрипт>), а pg.close() её не закрывает,
а снимает обработчики и уводит на пустую — следующая задача и следующий запуск скрипта работают в ней же.
Новая вкладка — только если служебная сейчас занята (две страницы нужны одновременно)."""
import os, sys

TAG = 'about:blank#work-' + (os.path.splitext(os.path.basename(sys.argv[0] or 'py'))[0] or 'py')


class WorkTab:
    def __init__(s, pg):
        s._pg, s._on, s._rt, s.busy = pg, [], False, True

    def on(s, ev, fn):
        s._on.append((ev, fn)); return s._pg.on(ev, fn)

    def once(s, ev, fn):
        s._on.append((ev, fn)); return s._pg.once(ev, fn)

    def route(s, *a, **k):
        s._rt = True; return s._pg.route(*a, **k)

    def close(s, *a, **k):
        for ev, fn in s._on:
            try: s._pg.remove_listener(ev, fn)
            except Exception: pass
        s._on = []
        if s._rt:
            try: s._pg.unroute_all()
            except Exception: pass
            s._rt = False
        try: s._pg.goto(TAG, timeout=15000)
        except Exception:
            try: s._pg.close()
            except Exception: pass
        s.busy = False

    def __getattr__(s, k): return getattr(s._pg, k)
    def __eq__(s, o): return (o._pg if isinstance(o, WorkTab) else o) is s._pg
    def __hash__(s): return id(s._pg)


_POOL = {}


def install():
    try:
        from playwright.sync_api._generated import BrowserContext
    except Exception:
        return
    if getattr(BrowserContext, '_worktab', False):
        return
    orig = BrowserContext.new_page

    def new_page(ctx, *a, **k):
        pool = _POOL.setdefault(id(ctx), [])
        pool[:] = [w for w in pool if not w._pg.is_closed()]
        for w in pool:
            if not w.busy:
                w.busy = True; return w
        mine = {id(w._pg) for w in pool}
        pg = next((x for x in ctx.pages if x.url == TAG and id(x) not in mine), None)   # с прошлого запуска
        if pg is None:
            pg = orig(ctx, *a, **k)
            try: pg.goto(TAG)
            except Exception: pass
        w = WorkTab(pg); pool.append(w)
        return w

    BrowserContext.new_page = new_page
    BrowserContext._worktab = True
