# 23.11 (владелец): выпущенные ролики больше не нужны — удаляем их тяжёлые файлы.
# «Выпущен» = время публикации прошло больше KEEP_DAYS назад (перезалив/«лучший в Инсту»/EN-перезалив берут видео в первые 72 ч).
# Удаляем ТОЛЬКО видео/аудио/картинки: out/<tag>*, in/<tag>.mp4, всё тяжёлое в work/<tag>/.
# json/txt/log оставляем — plan.json читают en_pilot, en_make, long.py, script_lab, write_plan. Папку src/ не трогаем (её берёт EN-сборка).
# Длинные: L<N>* удаляем, когда в work/L<N>en/result.json есть url (выложен на YouTube).
# Запуск вручную: python -X utf8 cleanup.py [--dry]
import datetime as dt, glob, json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
KEEP_DAYS = 4
HEAVY = ('.mp4', '.mov', '.mkv', '.webm', '.ts', '.wav', '.mp3', '.m4a', '.aac', '.jpg', '.jpeg', '.png')


def _load(name):
    try:
        return json.load(open(os.path.join(HERE, name), encoding='utf-8'))
    except Exception:
        return {}


def _rm(path, dry, acc):
    try:
        sz = os.path.getsize(path)
        if not dry:
            os.remove(path)
        acc[0] += sz; acc[1] += 1
    except OSError:
        pass


def _clean_tag(tag, dry, acc):
    for f in glob.glob(os.path.join(HERE, 'out', tag + '.*')) + glob.glob(os.path.join(HERE, 'out', tag + '_*')):
        if f.lower().endswith(HEAVY):
            _rm(f, dry, acc)
    for f in glob.glob(os.path.join(HERE, 'in', tag + '.mp4')):
        _rm(f, dry, acc)
    w = os.path.join(HERE, 'work', tag)
    if os.path.isdir(w):
        for root, _, files in os.walk(w):
            for f in files:
                if f.lower().endswith(HEAVY):
                    _rm(os.path.join(root, f), dry, acc)


def clean_published(dry=False, log=print):
    now = dt.datetime.now(dt.timezone.utc)
    acc = [0, 0]; tags = []
    for state, pre in (('pilot_state.json', 'n'), ('en_state.json', 'en')):
        for i in _load(state).get('items', []):
            try:
                at = dt.datetime.fromisoformat(i['at'])
            except Exception:
                continue
            if now - at < dt.timedelta(days=KEEP_DAYS):
                continue
            tag = f"{pre}{i['id']}"
            v = i.get('video')
            if v and os.path.exists(v):
                _rm(v, dry, acc)
            _clean_tag(tag, dry, acc); tags.append(tag)
    for res in glob.glob(os.path.join(HERE, 'work', 'L*en', 'result.json')):
        try:
            if not json.load(open(res, encoding='utf-8')).get('url'):
                continue
        except Exception:
            continue
        n = re.match(r'L(\d+)en$', os.path.basename(os.path.dirname(res))).group(1)
        for d in glob.glob(os.path.join(HERE, 'work', f'L{n}*')) + glob.glob(os.path.join(HERE, 'out', f'L{n}*')) + glob.glob(os.path.join(HERE, 'in', f'L{n}*')):
            t = os.path.basename(d)
            if not re.match(rf'L{n}(?!\d)', t):
                continue
            if os.path.isdir(d):
                _clean_tag(t, dry, acc)
            elif d.lower().endswith(HEAVY):
                _rm(d, dry, acc)
    gb = acc[0] / 2**30
    log(f"чистка выпущенных{' (проба)' if dry else ''}: {acc[1]} файлов, {gb:.1f} ГБ")
    return gb


if __name__ == '__main__':
    clean_published(dry='--dry' in sys.argv)
