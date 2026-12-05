"""Есть ли вход на площадках: смотрим куки в рабочих Chrome (:9334 VideoRils, :9335 Host), вкладки не открываем"""
from playwright.sync_api import sync_playwright

NEED = {                                         # площадка: (сайт, куки входа — хватит любой)
    'youtube': ('https://www.youtube.com', {'SAPISID', 'LOGIN_INFO', '__Secure-3PSID'}),
    'tiktok': ('https://www.tiktok.com', {'sessionid', 'sid_tt'}),
    'instagram': ('https://www.instagram.com', {'sessionid'}),
    'vk': ('https://vk.ru', {'remixsid', 'remixnsid'}),
    'facebook': ('https://www.facebook.com', {'c_user'}),
}
PORTS = {'vr': (9334, ('youtube', 'tiktok', 'facebook')), 'na': (9335, ('youtube', 'tiktok', 'instagram')),
         'en': (9336, ('youtube', 'facebook'))}      # английский Host: US YouTube + Facebook


def _up(port):
    import urllib.request
    try:
        urllib.request.urlopen(f'http://127.0.0.1:{port}/json/version', timeout=2); return True
    except Exception:
        return False


TABS = {                                         # вкладки площадок: сразу видно, где вход есть, где нет
    'vr': ['https://studio.youtube.com', 'https://www.tiktok.com/tiktokstudio/content', 'https://www.facebook.com'],
    'na': ['https://studio.youtube.com', 'https://www.tiktok.com/tiktokstudio/content', 'https://www.instagram.com'],
    'en': ['https://studio.youtube.com', 'https://www.facebook.com'],
}


def start_browsers():
    """Открыть оба рабочих Chrome, если закрыты (после перезагрузки) — иначе вход не проверить"""
    import json, subprocess, time
    import os
    from config import CFG as na, path as cfg_path
    vr = json.load(open(os.path.join(cfg_path('sister_autopilot_dir'), 'config.json'), encoding='utf-8'))
    started = False
    for port, exe, prof, urls in ((vr['cdp_port'], vr['chrome'], vr['chrome_profile'], TABS['vr']), (na['social_cdp'], na['chrome'], na['social_profile'], TABS['na']),
                                  (na.get('en_cdp', 9336), na['chrome'], na.get('en_profile', ''), TABS['en'])):
        if not _up(port):
            import winpos
            subprocess.Popen([exe, f'--remote-debugging-port={port}', '--mute-audio', *winpos.BG_FLAGS, f'--user-data-dir={prof}', *urls],
                             creationflags=0x00000008)      # DETACHED_PROCESS: живёт отдельно от панели
            started = True
    if started:
        for _ in range(30):
            time.sleep(1)
            if _up(vr['cdp_port']) and _up(na['social_cdp']):
                break
        time.sleep(3)


def check():
    """{'vr': {'youtube': True, ...}, 'na': {...}}; None — браузер не запущен"""
    res = {}
    with sync_playwright() as p:
        for proj, (port, plats) in PORTS.items():
            try:
                ctx = p.chromium.connect_over_cdp(f'http://127.0.0.1:{port}', timeout=8000).contexts[0]
                res[proj] = {}
                for pl in plats:
                    url, names = NEED[pl]
                    res[proj][pl] = any(c['name'] in names and c['value'] for c in ctx.cookies(url))
            except Exception:
                res[proj] = None
    return res


if __name__ == '__main__':
    print(check())
