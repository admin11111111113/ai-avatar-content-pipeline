# Уборка вкладок в Chrome автопилотов: вкладки, брошенные оборванными прогонами, и дубли, которые открывают сами сайты.
# На каждый сайт остаётся одна вкладка (входы живут в профиле, не во вкладках). Общий для Host и VideoRils.
import json, msvcrt, os, urllib.request
from urllib.parse import urlparse

from config import path as cfg_path
VR_LOCK = os.path.join(cfg_path('sister_autopilot_dir'), 'autopilot.lock')
NA_LOCK = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'pilot.lock')
JUNK = ('chrome://whats-new', 'chrome://newtab', 'about:blank')
KEEP = ('heygen.com',)                         # HeyGen не трогаем: там могут быть открытые проекты владельца


def free(path):
    """Чужой автопилот сейчас не работает (его замок свободен)"""
    f = open(path, 'a')
    try:
        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1); return True
    except OSError:
        return False
    finally:
        f.close()


def tidy(port, keep=1):
    try:
        pages = [t for t in json.load(urllib.request.urlopen(f'http://127.0.0.1:{port}/json/list', timeout=5)) if t['type'] == 'page']
    except Exception:
        return 0                                 # Chrome закрыт — убирать нечего
    seen, close = {}, []
    for t in pages:                              # список идёт от последней активной — её (и ещё keep-1 свежих) оставляем
        host = urlparse(t['url']).netloc
        if host.endswith(KEEP):
            continue
        if (t['url'].startswith(JUNK) and keep == 1) or seen.get(host, 0) >= keep:
            close.append(t)
        seen[host] = seen.get(host, 0) + 1
    if len(close) == len(pages):                 # совсем без вкладок Chrome закроется
        close = close[1:]
    for t in close:
        try:
            urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{port}/json/close/{t['id']}", method='PUT'), timeout=5)
        except Exception:
            pass
    return len(close)


def tidy_after(other_lock, ports):
    """Вызывать в конце прогона: убираем, только если второй автопилот не грузит ролики в тот же Chrome"""
    # второй автопилот работает в том же Chrome — его вкладка может быть среди дублей: оставляем по 2 свежих на сайт
    # (раньше в этом случае не убирали вовсе — за день копилось по 6 вкладок Studio/VK/TikTok/FB, 01.11)
    keep = 1 if free(other_lock) else 2
    return sum(tidy(p, keep) for p in ports)
