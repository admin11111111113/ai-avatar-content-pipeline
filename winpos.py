"""Рабочие Chrome живут за краем экрана и не мешают работать; показываем окно только когда нужен человек (вход)"""
import os, sys, time

HOLD = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'show_hold.txt')   # человек сам открыл окна ярлыком — автопилот час их не прячет
MUTE_JS = ("(()=>{const m=e=>{try{e.muted=true;e.volume=0}catch(_){}};"
           "const p=HTMLMediaElement.prototype.play;HTMLMediaElement.prototype.play=function(){m(this);return p.apply(this,arguments)};"
           "document.querySelectorAll('video,audio').forEach(m)})()")


def mute(browser):
    """Без звука в рабочих Chrome — даже если окно запущено без --mute-audio (пользователь: «звук в браузере»)"""
    for ctx in browser.contexts:
        try:
            ctx.add_init_script(MUTE_JS)
            for pg in ctx.pages:
                try: pg.evaluate(MUTE_JS)
                except Exception: pass
        except Exception:
            pass


def held():
    try: return time.time() < float(open(HOLD).read().strip())
    except (OSError, ValueError): return False

# старт окна за экраном + страницы работают в фоне без замедления
BG_FLAGS = ['--window-position=-32000,-32000', '--disable-backgrounding-occluded-windows',
            '--disable-renderer-backgrounding', '--disable-background-timer-throttling']


def _windows(browser):
    s = browser.new_browser_cdp_session()
    ids = {}
    for t in s.send('Target.getTargets')['targetInfos']:
        if t['type'] == 'page':
            try:
                w = s.send('Browser.getWindowForTarget', {'targetId': t['targetId']})
                ids[w['windowId']] = w['bounds']
            except Exception:
                pass
    return s, ids


def hide(browser):
    """Все окна этого Chrome — за экран (не сворачиваем: свёрнутые Chrome притормаживает)"""
    mute(browser)
    if held():                                   # человек смотрит окна — не утаскиваем из-под рук
        return
    try:
        s, ids = _windows(browser)
        for wid, b in ids.items():
            if b.get('left', 0) <= -20000:
                continue
            if b.get('windowState') != 'normal':
                s.send('Browser.setWindowBounds', {'windowId': wid, 'bounds': {'windowState': 'normal'}})
                time.sleep(0.5)                          # из свёрнутого Chrome не двигает окно сразу
            s.send('Browser.setWindowBounds', {'windowId': wid, 'bounds': {'left': -32000, 'top': -32000}})
    except Exception:
        pass


def _os_front(title):
    """Windows-окно с этим заголовком — поверх всех (иначе логин прячется под терминалом)"""
    try:
        import ctypes
        from ctypes import wintypes
        u = ctypes.windll.user32; want = (title or '').lower()[:40]; hit = []
        def cb(h, _):
            if u.IsWindowVisible(h):
                n = u.GetWindowTextLengthW(h); b = ctypes.create_unicode_buffer(n + 1); u.GetWindowTextW(h, b, n + 1)
                if want and want in b.value.lower(): hit.append(h)
            return True
        u.EnumWindows(ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)(cb), 0)
        for h in hit[:1]:
            u.ShowWindow(h, 9); u.keybd_event(0x12, 0, 0, 0); u.keybd_event(0x12, 0, 2, 0)
            u.SetWindowPos(h, -1, 0, 0, 0, 0, 3); u.SetWindowPos(h, -2, 0, 0, 0, 0, 3); u.SetForegroundWindow(h)
    except Exception:
        pass


def show(page):
    """Окно с этой вкладкой — на экран и вперёд (просим человека войти)"""
    try:
        s = page.context.new_cdp_session(page)
        wid = s.send('Browser.getWindowForTarget')['windowId']
        s.send('Browser.setWindowBounds', {'windowId': wid, 'bounds': {'windowState': 'normal'}})
        s.send('Browser.setWindowBounds', {'windowId': wid, 'bounds': {'left': 60, 'top': 40, 'width': 1400, 'height': 900}})
    except Exception:
        pass
    try:
        page.bring_to_front()
    except Exception:
        pass
    try:
        time.sleep(1); _os_front(page.title())
    except Exception:
        pass


if __name__ == '__main__':      # winpos.py show|hide [порты…] — вручную
    from playwright.sync_api import sync_playwright
    mode, ports = sys.argv[1], [int(x) for x in sys.argv[2:]] or [9334, 9335, 9336]
    if mode == 'show':
        open(HOLD, 'w').write(str(time.time() + 3600))
    with sync_playwright() as p:
        for port in ports:
            try:
                br = p.chromium.connect_over_cdp(f'http://127.0.0.1:{port}', timeout=8000)
            except Exception:
                continue
            if mode == 'hide':
                try: os.remove(HOLD)
                except OSError: pass
                hide(br)
            else:
                pgs = br.contexts[0].pages
                if pgs:
                    show(pgs[0])


try:                                              # 01.12: по одной рабочей вкладке, не плодить новые (worktab.py)
    import worktab; worktab.install()
except Exception:
    pass
