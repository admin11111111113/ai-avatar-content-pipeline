# Автопилот Host — общее: настройки, очередь роликов, журнал, уведомления, Chrome, нейросети (Claude → Groq)
import json, os, re, socket, subprocess, time, datetime as dt, urllib.request
import winpos
from config import CFG, CFG_PATH, HOST, path as cfg_path

HERE = os.path.dirname(os.path.abspath(__file__))
if CFG.get('boost_until') and str(__import__('datetime').date.today()) >= CFG['boost_until'] and CFG.get('after_boost'):
    CFG.update(CFG.pop('after_boost')); CFG.pop('boost_until')   # сброс кредитов HeyGen: буст кончился — обычный темп, с чистого листа
    json.dump(CFG, open(CFG_PATH, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
STATE = os.path.join(HERE, 'pilot_state.json')
LOGF = os.path.join(HERE, 'pilot.log')
STATUS = os.path.join(HERE, 'pilot_status.json')       # что видит окно программы: зелёные/красные точки
MSK = dt.timezone(dt.timedelta(hours=3))


def log(*a):
    line = f'{dt.datetime.now():%d.%m %H:%M:%S} ' + ' '.join(str(x) for x in a)
    print(line, flush=True)
    with open(LOGF, 'a', encoding='utf-8') as f:
        f.write(line + '\n')


def load():
    try:
        return json.load(open(STATE, encoding='utf-8'))
    except FileNotFoundError:
        return {'items': [], 'used_src': [], 'next_id': 1}


def save(st):
    tmp = STATE + '.tmp'
    json.dump(st, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    os.replace(tmp, STATE)


DIAG = os.path.join(HERE, 'diag')                       # снимки страницы при сбое: что было на экране в момент ошибки


def snap(pg, tag):
    """Скриншот + адрес и текст страницы в diag/ — чтобы разбирать сбои по факту, а не гадать; хранит последние 60 файлов"""
    try:
        os.makedirs(DIAG, exist_ok=True)
        base = os.path.join(DIAG, f'{dt.datetime.now():%m%d_%H%M%S}_{tag}')
        pg.screenshot(path=base + '.png')
        with open(base + '.txt', 'w', encoding='utf-8') as f:
            f.write(pg.url + '\n\n' + pg.inner_text('body')[:4000])
        old = sorted(os.listdir(DIAG))
        for x in old[:-60]:
            os.remove(os.path.join(DIAG, x))
        log('  снимок сбоя:', os.path.relpath(base, HERE) + '.png')
    except Exception as e:
        log('  снимок сбоя не сделан:', str(e)[:80])


def set_status(key, ok, text):
    """Строка в окне программы: ok=True — зелёная точка, False — красная, None — серая (ещё не проверяли)"""
    try:
        s = json.load(open(STATUS, encoding='utf-8'))
    except (FileNotFoundError, ValueError):
        s = {}
    s[key] = {'ok': ok, 'text': text, 'at': dt.datetime.now().strftime('%d.%m %H:%M')}
    tmp = STATUS + '.tmp'
    json.dump(s, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    os.replace(tmp, STATUS)


def problems_to_notify(problems, need=3, every_h=6):
    """Окно только если та же проблема держится need запусков подряд; повтор не чаще раза в every_h ч"""
    path = os.path.join(HERE, 'problems_state.json')
    try:
        old = json.load(open(path, encoding='utf-8'))
    except Exception:
        old = {}
    now = dt.datetime.now()
    new, out = {}, []
    for p in dict.fromkeys(problems):
        k = re.sub(r'#?\d+', 'N', p)[:80]               # «ролик #39» и «ролик #40» — одна и та же проблема
        r = old.get(k, {'n': 0, 'last': ''}); r['n'] += 1
        last = dt.datetime.fromisoformat(r['last']) if r['last'] else None
        if r['n'] >= need and (last is None or now - last >= dt.timedelta(hours=every_h)):
            out.append(p); r['last'] = now.isoformat()
        new[k] = r
    json.dump(new, open(path, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    return out



def tg_owner(text, who):
    """27.11 (владелец): каждая тревога автопилота — ещё и в Телеграм владельцу (отдельный бот для алертов), окно на ПК он не видит.
    Файл paths.owner_alert_env: строки CTI_TG_CHAT_ID=... и CTI_TG_BOT_TOKEN=..."""
    import threading, urllib.request, urllib.parse, json as _j, time as _t
    def _send():
        try:
            cfg = dict(l.strip().split('=', 1) for l in open(cfg_path('owner_alert_env'), encoding='utf-8') if '=' in l)
            d = urllib.parse.urlencode({'chat_id': cfg['CTI_TG_CHAT_ID'], 'text': f'⚠️ {who}\n\n{text}'[:3900],
                                        'disable_web_page_preview': 'true'}).encode()
            for _ in range(3):
                try:
                    if _j.load(urllib.request.urlopen(f"https://api.telegram.org/bot{cfg['CTI_TG_BOT_TOKEN']}/sendMessage", d, timeout=30)).get('ok'):
                        return
                except Exception:
                    pass
                _t.sleep(20)
        except Exception:
            pass
    threading.Thread(target=_send).start()


def notify(text):
    """Окно поверх всех окон (не ждём, пока закроют)"""
    tg_owner(text, 'Автопилот Host')
    ps = os.path.join(HERE, 'notify.ps1')
    with open(ps, 'w', encoding='utf-8-sig') as f:
        f.write("Add-Type -AssemblyName System.Windows.Forms\n"
                "$f = New-Object System.Windows.Forms.Form -Property @{TopMost=$true}\n"
                f"[System.Windows.Forms.MessageBox]::Show($f, '{text.replace(chr(39), chr(39) * 2)}', 'Автопилот Host', 'OK', 'Warning') | Out-Null\n")
    subprocess.Popen(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-WindowStyle', 'Hidden', '-File', ps],
                     creationflags=0x08000000)


def ask(text, title='Автопилот Host', wait_min=30):
    """Окно ПОСЕРЕДИНЕ экрана поверх всех окон с кнопками ОК/Отмена; ждём ответа (не дольше wait_min). True — нажали ОК"""
    ps = os.path.join(HERE, 'ask.ps1')
    with open(ps, 'w', encoding='utf-8-sig') as f:
        f.write("Add-Type -AssemblyName System.Windows.Forms\n"
                "$f = New-Object System.Windows.Forms.Form -Property @{TopMost=$true; StartPosition='CenterScreen'}\n"
                f"$r = [System.Windows.Forms.MessageBox]::Show($f, '{text.replace(chr(39), chr(39) * 2)}', '{title}', 'OKCancel', 'Warning')\n"
                "if ($r -eq 'OK') { exit 0 } else { exit 1 }\n")
    try:
        r = subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-WindowStyle', 'Hidden', '-File', ps],
                           timeout=wait_min * 60, creationflags=0x08000000)
        return r.returncode == 0
    except subprocess.TimeoutExpired:
        log(f'никто не ответил за {wait_min} мин:', text.splitlines()[0])
        return False


LOGIN = {'youtube': ('YouTube', 'https://studio.youtube.com/'),
         'tiktok': ('TikTok', 'https://www.tiktok.com/login'),
         'instagram': ('Instagram', 'https://www.instagram.com/accounts/login/'),
         'heygen': ('HeyGen', 'https://app.heygen.com/login')}


def ask_login(service, pg):
    """Слетел вход: открываем страницу входа в Chrome на переднем плане и просим войти и нажать ОК — потом продолжаем"""
    name, url = LOGIN[service]
    try:
        pg.goto(url, timeout=60000); winpos.show(pg)   # окно входа — на экран
    except Exception:
        pass
    log(f'{name}: нет входа — прошу войти')
    return ask(f'Слетел вход в {name}.\n\nВойдите в {name} в открывшемся окне Chrome '
               f'и нажмите ОК — автопилот продолжит сам.\n\nОтмена — пропустить {name} до следующего запуска.')


# ---------- Chrome: :9334 — HeyGen (общий с автопилотом VideoRils), :9335 — соцсети Host
def chrome_up(port):
    try:
        socket.create_connection(('127.0.0.1', port), timeout=2).close()
        return True
    except OSError:
        return False


def chrome_pid(port, unmuted_only=False):
    """PID главного процесса Chrome на порту (unmuted_only — только если запущен без --mute-audio)"""
    cond = " -and $_.CommandLine -notmatch 'mute-audio'" if unmuted_only else ''
    try:
        out = subprocess.run(['powershell', '-NoProfile', '-Command',
                              "Get-CimInstance Win32_Process -Filter \"Name='chrome.exe'\" | Where-Object { $_.CommandLine -match "
                              f"'remote-debugging-port={port}' -and $_.CommandLine -notmatch '--type='{cond} }} | "
                              "ForEach-Object { $_.ProcessId }"], capture_output=True, text=True, timeout=30).stdout.split()
        return int(out[0]) if out else None
    except Exception:
        return None


def kill_chrome(port, pid):
    subprocess.run(['taskkill', '/PID', str(pid), '/F'], capture_output=True)
    for _ in range(15):
        time.sleep(1)
        if not chrome_up(port): break


def connect_cdp(p, port, profile):
    """Подключение к Chrome; 04.11 окно :9335 зависло (порт отвечает, CDP нет) — убиваем и открываем заново, входы в профиле сохраняются"""
    ensure_chrome(port, profile)
    try:
        return p.chromium.connect_over_cdp(f"http://127.0.0.1:{port}", timeout=90000)
    except Exception as e:
        pid = chrome_pid(port)
        if not pid: raise
        log(f'Chrome :{port} завис ({str(e).splitlines()[0][:60]}) — перезапускаю')
        kill_chrome(port, pid)
        ensure_chrome(port, profile)
        return p.chromium.connect_over_cdp(f"http://127.0.0.1:{port}", timeout=90000)


def unmuted_pid(port):
    """PID рабочего Chrome на этом порту, если он запущен БЕЗ --mute-audio (пользователь: звук видео разбудил ночью)"""
    try:
        out = subprocess.run(['powershell', '-NoProfile', '-Command',
                              "Get-CimInstance Win32_Process -Filter \"Name='chrome.exe'\" | Where-Object { $_.CommandLine -match "
                              f"'remote-debugging-port={port}' -and $_.CommandLine -notmatch '--type=' -and $_.CommandLine -notmatch 'mute-audio' }} | "
                              "ForEach-Object { $_.ProcessId }"], capture_output=True, text=True, timeout=30).stdout.split()
        return int(out[0]) if out else None
    except Exception:
        return None


def ensure_chrome(port, profile):
    pid = unmuted_pid(port) if chrome_up(port) else None
    if pid:                                      # окно со звуком — перезапускаем без звука (входы в профиле сохраняются)
        log(f'Chrome :{port} был со звуком — перезапускаю без звука')
        subprocess.run(['taskkill', '/PID', str(pid), '/F'], capture_output=True)
        for _ in range(15):
            time.sleep(1)
            if not chrome_up(port): break
    if chrome_up(port):
        return
    log(f'Chrome :{port} не запущен — открываю')
    subprocess.Popen([CFG['chrome'], f'--remote-debugging-port={port}', '--mute-audio', *winpos.BG_FLAGS, f'--user-data-dir={profile}', 'about:blank'],
                     creationflags=0x00000008)
    for _ in range(30):
        time.sleep(2)
        if chrome_up(port):
            time.sleep(5); return
    raise RuntimeError(f'Chrome :{port} не открылся')


def heygen_ctx(p):
    br = connect_cdp(p, CFG['heygen_cdp'], CFG['heygen_profile'])
    winpos.hide(br)                                      # работаем за краем экрана — не мешаем человеку
    return br.contexts[0]


def social_ctx(p):
    br = connect_cdp(p, CFG['social_cdp'], CFG['social_profile'])
    winpos.hide(br)
    return br.contexts[0]


def page_for(ctx, host, url):
    """Вкладка площадки: берём открытую, иначе новая (вкладки не закрываем — там входы)"""
    pg = next((x for x in ctx.pages if host in x.url), None) or ctx.new_page()
    if url:
        pg.goto(url, timeout=90000)
    return pg


# ---------- нейросети
def groq_keys():
    raw = open(cfg_path('groq_keys_file'), encoding='utf-8').read()   # файл с ключами Groq API, по одному в строке
    return re.findall(r'gsk[_][A-Za-z0-9]+', raw)


def groq_chat(system, user, model='openai/gpt-oss-120b'):
    body = json.dumps({'model': model, 'messages': [{'role': 'system', 'content': system}, {'role': 'user', 'content': user}],
                       'temperature': 0.8, 'max_completion_tokens': 6000}).encode()
    err = None
    for k in groq_keys():                        # ключ не сработал — следующий
        try:
            r = urllib.request.Request('https://api.groq.com/openai/v1/chat/completions', body,
                                       {'Authorization': 'Bearer ' + k, 'Content-Type': 'application/json', 'User-Agent': 'Mozilla/5.0'})
            return json.load(urllib.request.urlopen(r, timeout=180))['choices'][0]['message']['content']
        except Exception as e:
            err = e
    raise RuntimeError(f'Groq: {err}')


def groq_transcribe(path):
    """Расшифровка чужого видео (язык определяется сам) — Groq whisper-large-v3-turbo"""
    import uuid
    data = open(path, 'rb').read()
    b = uuid.uuid4().hex
    body = (f'--{b}\r\nContent-Disposition: form-data; name="model"\r\n\r\nwhisper-large-v3-turbo\r\n'
            f'--{b}\r\nContent-Disposition: form-data; name="response_format"\r\n\r\ntext\r\n'
            f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="a.mp3"\r\nContent-Type: audio/mpeg\r\n\r\n').encode() + data + f'\r\n--{b}--\r\n'.encode()
    err = None
    for k in groq_keys():
        try:
            r = urllib.request.Request('https://api.groq.com/openai/v1/audio/transcriptions', body,
                                       {'Authorization': 'Bearer ' + k, 'Content-Type': f'multipart/form-data; boundary={b}', 'User-Agent': 'Mozilla/5.0'})
            return urllib.request.urlopen(r, timeout=180).read().decode('utf-8').strip()
        except Exception as e:
            err = e
    raise RuntimeError(f'Groq whisper: {err}')


def claude(prompt, cwd, timeout=900):
    """Claude Code на этом ПК (подписка пользователя): видит картинки в cwd через Read"""
    import shutil                                # задание — через stdin: длинный текст с кавычками не ломает командную строку
    exe = shutil.which('claude.cmd') or shutil.which('claude') or 'claude'
    env = dict(os.environ)
    try:                                         # 23.11: без годового токена из реестра — «OAuth session expired» → claude: 1 → сценарии писал Groq
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, 'Environment') as k:
            env['CLAUDE_CODE_OAUTH_TOKEN'] = winreg.QueryValueEx(k, 'CLAUDE_CODE_OAUTH_TOKEN')[0]
    except OSError:
        pass
    r = subprocess.run([exe, '-p', 'Выполни задание из ввода.', '--output-format', 'text', '--allowedTools', 'Read', '--add-dir', cwd],
                       input=prompt, cwd=cwd, capture_output=True, text=True, encoding='utf-8', timeout=timeout,
                       creationflags=0x08000000, env=env)
    if r.returncode != 0 or not r.stdout.strip():
        raise RuntimeError(f'claude: {r.returncode} {r.stderr[-300:]}')
    return r.stdout


def json_from(text):
    m = re.search(r'\{.*\}', text, re.S)
    if not m:
        raise ValueError('нет JSON в ответе')
    try:
        return json.loads(m.group(0))
    except ValueError:                           # 16.11: после JSON модель дописала текст с «}» → «Extra data», разбор дня не записался
        dec = json.JSONDecoder()
        for i in (k for k, ch in enumerate(text) if ch == '{'):
            try:
                return dec.raw_decode(text, i)[0]
            except ValueError:
                continue
        raise
