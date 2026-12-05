# Телеграм-канал: ролик + подробный разбор (бот-админ канала, токен в paths.tg_token_file)
import json, os, time, uuid, urllib.request
from pilot_common import CFG, HERE
from config import path as cfg_path

TOKEN = open(os.path.join(HERE, cfg_path('tg_token_file', 'tg_token.txt')), encoding='utf-8').read().strip()


def api(method, **params):
    r = urllib.request.Request(f'https://api.telegram.org/bot{TOKEN}/{method}', json.dumps(params).encode(),
                               {'Content-Type': 'application/json'})
    return json.load(urllib.request.urlopen(r, timeout=60))


def send_video(path, caption, chat=None):
    b = uuid.uuid4().hex
    parts = []
    for k, v in (('chat_id', chat or CFG['tg_channel']), ('caption', caption), ('parse_mode', 'HTML'), ('supports_streaming', 'true'),
                 ('disable_notification', 'true' if chat else 'false')):   # в личку-склад — без звука
        parts.append(f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    parts.append(f'--{b}\r\nContent-Disposition: form-data; name="video"; filename="v.mp4"\r\nContent-Type: video/mp4\r\n\r\n'.encode()
                 + open(path, 'rb').read() + f'\r\n--{b}--\r\n'.encode())
    r = urllib.request.Request(f'https://api.telegram.org/bot{TOKEN}/sendVideo', b''.join(parts),
                               {'Content-Type': f'multipart/form-data; boundary={b}'})
    return json.load(urllib.request.urlopen(r, timeout=300))


def publish(video, short_caption, post):
    """Ролик с короткой подписью, следом — подробный разбор отдельным сообщением"""
    v = send_video(video, short_caption)
    if not v.get('ok'):
        raise RuntimeError(f'ТГ видео: {v}')
    p = api('sendMessage', chat_id=CFG['tg_channel'], text=post, parse_mode='HTML', disable_web_page_preview=True)
    if not p.get('ok'):
        raise RuntimeError(f'ТГ пост: {p}')
    return True


def bot_ok():
    try:
        m = api('getChatMember', chat_id=CFG['tg_channel'], user_id=int(TOKEN.split(':')[0]))
        return bool(m.get('ok') and m['result']['status'] == 'administrator')
    except Exception as e:                       # 11.11: сбой сети ≠ «бот не админ» — None, без ложной тревоги
        print('ТГ: проверка бота не удалась:', str(e)[:150])
        return None


# ---- отложка через Cloudflare Worker (свой планировщик постов). workers.dev у провайдера режется до ~100 КБ/с, поэтому сам ролик
# грузим в закрытый канал-склад (CFG tg_store), а облаку отдаём только его file_id + разбор + время — в слот оно перешлёт в канал
CLOUD = cfg_path('cloud_scheduler_url')


def _cloud(path, method='GET', data=None, **q):
    key = open(cfg_path('cloud_admin_key_file'), encoding='utf-8').read().strip()
    qs = '&'.join(f'{k}={v}' for k, v in {'key': key, **q}.items())
    r = urllib.request.Request(f'{CLOUD}{path}?{qs}', data, {'Content-Type': 'application/json', 'User-Agent': 'Mozilla/5.0'}, method=method)
    return json.load(urllib.request.urlopen(r, timeout=60))


def schedule(item_id, video, short_caption, post, at_iso):
    """Ролик — в канал-склад (быстро, подписчики не видят), облаку — file_id: в at_iso оно само выложит ролик и разбор"""
    for n in range(3):                            # сеть иногда рвёт загрузку («write operation timed out») — повторяем
        try:
            v = send_video(video, f'#{item_id} → {at_iso}', CFG['tg_store']); break
        except OSError:
            if n == 2: raise
            time.sleep(30)
    if not v.get('ok'):
        raise RuntimeError(f'склад: {v}')
    if int(CFG['tg_store']) > 0:                  # склад = личка владельца: file_id получен, сообщение не копим
        try:
            api('deleteMessage', chat_id=CFG['tg_store'], message_id=v['result']['message_id'])
        except Exception:
            pass
    r = _cloud('/vmeta', 'POST', json.dumps({'id': str(item_id), 'at': at_iso, 'file_id': v['result']['video']['file_id'],
                                             'caption': short_caption, 'post': post}).encode())
    if not r.get('ok'):
        raise RuntimeError(f'облако: {r}')
    return True


def cloud_list():
    return _cloud('/videos')
