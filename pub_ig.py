# Instagram Reels Host: загрузка с отложенной публикацией (instagram.com, Chrome соцсетей :9335)
#   Создать → Публикация → файл → обрезка «Оригинал» → Далее ×2 → подпись, метка ИИ, «Запланировать» дата/время
#   «Где поделиться: Facebook» (чужой профиль) — всегда ВЫКЛ.
import os, re, time
from pilot_common import log
from config import ids

SCHEDULE = True
MONTHS = ['январь', 'февраль', 'март', 'апрель', 'май', 'июнь', 'июль', 'август', 'сентябрь', 'октябрь', 'ноябрь', 'декабрь']
MON_SHORT = ['янв.', 'февр.', 'мар.', 'апр.', 'мая', 'июн.', 'июл.', 'авг.', 'сент.', 'окт.', 'нояб.', 'дек.']


def logged_in(pg):
    pg.goto(f"https://www.instagram.com/{ids('ig_handle')}/", timeout=60000); time.sleep(6)
    return pg.locator('svg[aria-label="Новая публикация"]').count() > 0


def _switches(d):
    return d.locator('input[type=checkbox]')     # [метка ИИ, запланировать, поделиться в Facebook]


def _set(sw, i, on):
    if sw.nth(i).is_checked() != on:
        sw.nth(i).click(force=True); time.sleep(1.5)


def _no_fb(pg):
    """25.11: при выключении Facebook Instagram спрашивает «Отключить публикацию на Facebook?» — «Не делиться этим видео Reels»"""
    x = pg.get_by_text('Не делиться этим видео Reels', exact=True)
    if x.count() and x.first.is_visible():
        x.first.click(); time.sleep(1.5); log('  IG: Facebook для этого ролика выключен'); return True
    return False


def _keep(pg):
    """Окно «Отменить публикацию?» (всплывает от лишнего клика мимо) — жмём «Отмена», остаёмся в публикации"""
    if _no_fb(pg): return True
    b = pg.get_by_role('button', name='Отмена', exact=True)
    if pg.get_by_text('Отменить публикацию?').count() and b.count():
        b.last.click(); time.sleep(1.5); log('  IG: закрыл «Отменить публикацию?» — продолжаю')
        return True
    return False


def _click(pg, loc, tries=3):
    for k in range(tries):
        try:
            loc.click(timeout=15000); return
        except Exception:
            if not _keep(pg) and k == tries - 1:
                raise


def upload(pg, video, caption, when):
    t = when.astimezone() if when else None    # время ПК (Instagram показывает местное)
    pg.goto('https://www.instagram.com/', timeout=60000); time.sleep(6)
    for b in ('Не сейчас', 'Not Now'):          # всплывашки «Включить уведомления» / «Сохранить данные входа» перекрывают кнопку (31.10)
        try:
            pg.get_by_role('button', name=b, exact=True).first.click(timeout=2000); time.sleep(1)
        except Exception:
            pass
    pg.locator('svg[aria-label="Новая публикация"]').first.click(); time.sleep(2)
    pg.get_by_text('Публикация', exact=True).first.click(); time.sleep(3)
    pg.locator('input[type=file]').last.set_input_files(video, timeout=240000)
    d = pg.locator('[role=dialog]').last
    d.get_by_text('Далее', exact=True).first.wait_for(timeout=120000); time.sleep(2)
    for b in ['OK', 'ОК']:                     # «Видео теперь публикуются как Reels»
        x = pg.get_by_role('button', name=b, exact=True)
        if x.count() and x.first.is_visible(): x.first.click(); time.sleep(1)
    d = pg.locator('[role=dialog]').last
    d.locator('svg[aria-label="Выбрать размер и обрезать"]').first.click(); time.sleep(1.5)
    pg.get_by_text('Оригинал', exact=True).first.click(); time.sleep(1.5)
    d.get_by_text('Далее', exact=True).first.click(); time.sleep(3)
    pg.locator('[role=dialog]').last.get_by_text('Далее', exact=True).first.click(); time.sleep(4)
    d = pg.locator('[role=dialog]').last
    cap = d.locator('[contenteditable=true]').first
    cap.click(); time.sleep(0.5)
    pg.keyboard.insert_text(caption[:2150]); time.sleep(1)
    sw = _switches(d)
    _set(sw, 2, False)                         # Facebook — не трогаем чужой профиль
    _no_fb(pg)
    try:
        _set(sw, 0, True)                      # метка ИИ (аватар — реалистичный ИИ)
        for b in ['Добавить', 'Подтвердить', 'OK', 'ОК']:
            x = pg.get_by_role('button', name=b, exact=True)
            if x.count() and x.last.is_visible(): x.last.click(); time.sleep(1)
    except Exception as e:
        log('  IG: метка ИИ:', str(e)[:80])
    _keep(pg)
    d = pg.locator('[role=dialog]').last; sw = _switches(d)
    if t:
        _set(sw, 1, True)
        d.get_by_text('Запланируйте публикацию контента', exact=True).scroll_into_view_if_needed()
        _click(pg, d.get_by_text(re.compile(r'^\s*[^,\s]{2,3},\s+\d+\s+\S+\s+\d{4}\s+г\.\s*$')).first); time.sleep(1.5)   # «пн, 26 окт. 2026 г.»
        want = f'{MONTHS[t.month - 1]} {t.year} г.'
        for _ in range(3):
            if pg.get_by_text(want, exact=True).count(): break
            _click(pg, pg.locator('[aria-label="Next month"]').first); time.sleep(0.8)
        cells = [c for c in pg.locator('[role=gridcell]').all() if c.inner_text().strip() == str(t.day) and c.is_visible()]
        (cells[-1] if t.day >= 15 and len(cells) > 1 else cells[0]).click(); time.sleep(1)
        for lab, val in (('Hours', t.hour), ('Minutes', t.minute)):
            f = d.locator(f'[aria-label="{lab}"]').first
            f.click(); pg.keyboard.type(f'{val:02d}'); time.sleep(0.6)
        pg.keyboard.press('Tab'); time.sleep(1)
        got = (d.locator('[aria-label="Hours"]').get_attribute('aria-valuenow'), d.locator('[aria-label="Minutes"]').get_attribute('aria-valuenow'))
        date_txt = f'{t.day} {MON_SHORT[t.month - 1]} {t.year} г.'
        if got != (str(t.hour), str(t.minute)) or date_txt not in re.sub(r'\s+', ' ', d.inner_text()):
            raise RuntimeError(f'Instagram: дата/время не выставились ({got}, нужно {date_txt} {t:%H:%M})')
        if _switches(d).nth(2).is_checked():
            raise RuntimeError('Instagram: включился Facebook — не публикую')
        if os.environ.get('IG_DRY'):
            raise RuntimeError('DRY: всё выставлено, не нажимаю')
        _keep(pg); _click(pg, d.get_by_text('Запланировать', exact=True).first)
    else:
        d.get_by_text('Поделиться', exact=True).first.click()
    for _ in range(120):                       # ждём подтверждения
        time.sleep(3)
        body = pg.locator('[role=dialog]').last.inner_text() if pg.locator('[role=dialog]').count() else ''
        if any(s in body for s in ('запланирован', 'опубликован', 'Публикация размещена', 'поделились')):
            time.sleep(2); pg.keyboard.press('Escape')
            return True
        if not pg.locator('[role=dialog]').count():
            return True
    raise RuntimeError('Instagram не подтвердил публикацию')
