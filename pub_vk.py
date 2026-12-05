# VK Клипы от имени сообщества «Host • AI channel» (Chrome VideoRils :9334 — там вход в ВК): загрузка → описание →
# «Запланировать» на то же время, что и остальные площадки (или сразу, если when=None). Логика календаря — из videorils_autopilot/vk.py.
import re, time

from config import ids
GROUP = ids('vk_group_name')
CLUB = ids('vk_club')
MONTHS = ['январь', 'февраль', 'март', 'апрель', 'май', 'июнь', 'июль', 'август', 'сентябрь', 'октябрь', 'ноябрь', 'декабрь']
GEN = ['января', 'февраля', 'марта', 'апреля', 'мая', 'июня', 'июля', 'августа', 'сентября', 'октября', 'ноября', 'декабря']
# ячейки календаря VK содержат скрытый текст «четверг, 1 октября 2026 г.»
DAY_JS = r"""(lbl)=>{const c=[...document.querySelectorAll('[role=gridcell]')].filter(e=>e.offsetParent&&e.getAttribute('aria-disabled')!='true'&&e.textContent.replace(/\s+/g,' ').includes(lbl));if(!c.length)return 'noday';c[0].click();return 'ok'}"""


def logged_in(pg):
    return any(c['name'] == 'remixsid' or c['name'].startswith('remixnsid') for c in pg.context.cookies(['https://vk.com', 'https://vk.ru']))


def _pick(pg, idx, val):
    pg.locator('input.vkuiInput__el').nth(idx).click(); time.sleep(0.8)
    for o in pg.locator('[role=option]').all():
        if o.inner_text().strip() == val:
            o.scroll_into_view_if_needed(); o.click(); time.sleep(0.6); return
    raise RuntimeError(f'нет варианта {val}')


def upload(pg, video, desc, when=None, log=print):
    pg.goto('https://vk.com/clips', timeout=60000); time.sleep(4)
    pg.get_by_text('Опубликовать', exact=True).last.click(); time.sleep(3)
    pg.locator('[data-testid=video_upload_modal] [role=button][aria-expanded]').first.click(); time.sleep(1.5)
    pg.get_by_text(GROUP, exact=True).last.click(); time.sleep(1.5)         # от имени сообщества Host, не VideoRils
    pg.locator('input[type=file][accept*="video"]').last.set_input_files(video, timeout=300000)   # 31.10: input уже не внутри video_upload_modal
    pg.wait_for_url('**/clips/upload-*', timeout=60000); time.sleep(4)
    if GROUP not in pg.locator('body').inner_text():
        raise RuntimeError('VK: клип грузится не в сообщество Host')
    d = pg.get_by_placeholder('О чём ваш клип?')
    d.click(); pg.keyboard.insert_text(desc); time.sleep(1)
    if when is not None:
        t = when.astimezone()                           # календарь VK — в часовом поясе браузера (местное время ПК)
        pg.get_by_text('Когда опубликовать', exact=True).first.click(); time.sleep(1.5)
        lbl = f', {t.day} {GEN[t.month - 1]}'
        r = 'noday'
        for _ in range(14):                             # листаем к нужному месяцу по полям «месяц» / «год»
            r = pg.evaluate(DAY_JS, lbl)
            if r == 'ok': break
            vals = [i.input_value().lower() for i in pg.locator('input[type=text]').all() if i.is_visible()]
            mon = next((MONTHS.index(v) for v in vals if v in MONTHS), None)
            year = next((int(v) for v in vals if v.isdigit() and len(v) == 4), None)
            if mon is None or year is None: break
            nav = 'Следующий месяц' if (year, mon) < (t.year, t.month - 1) else 'Предыдущий месяц'
            pg.get_by_role('button', name=re.compile(nav)).first.click(); time.sleep(0.7)
        if r != 'ok': raise RuntimeError('календарь VK: нет дня ' + lbl)
        time.sleep(0.8)
        _pick(pg, 0, f'{t.hour:02d}'); _pick(pg, 1, f'{t.minute:02d}')
        pg.keyboard.press('Escape'); time.sleep(0.4); pg.keyboard.press('Escape'); time.sleep(0.4)
        pg.get_by_text('Описание', exact=True).first.click(); time.sleep(0.8)      # закрыть календарь
        summary = pg.get_by_text(re.compile(r'^(\d{1,2} \S+|Сегодня|Завтра) в \d{1,2}:\d{2}$')).first.inner_text().strip()
        day_ok = summary.startswith(f'{t.day} {GEN[t.month - 1][:3]}') or summary.split(' в ')[0] in ('Сегодня', 'Завтра')
        if not day_ok or not summary.endswith(f'в {t.hour}:{t.minute:02d}'):
            raise RuntimeError('VK: дата/время не выставились: ' + summary)
        log(f'  VK: в форме «{summary}»')
        btn = pg.get_by_role('button', name=re.compile('^Запланировать'))
    else:
        btn = pg.get_by_role('button', name=re.compile('^Опубликовать'))
    for _ in range(450):                                # ждём, пока VK обработает видео (вечером бывает >5 мин — 31.10 #24)
        if btn.count() and btn.last.is_enabled() and btn.last.get_attribute('aria-disabled') != 'true': break
        time.sleep(2)
    else:
        raise RuntimeError('VK обрабатывал клип дольше 15 мин — повтор в следующий проход')
    btn.last.click(); time.sleep(8)
    if '/clips/upload-' in pg.url and pg.get_by_placeholder('О чём ваш клип?').count():
        raise RuntimeError('VK не подтвердил публикацию')
