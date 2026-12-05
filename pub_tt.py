# TikTok Host: загрузка с отложенной публикацией (TikTok Studio, не дальше 10 дней). pg — НОВАЯ вкладка на каждый ролик
import re, time
from pilot_common import log

MONTHS = ['Январь', 'Февраль', 'Март', 'Апрель', 'Май', 'Июнь', 'Июль', 'Август', 'Сентябрь', 'Октябрь', 'Ноябрь', 'Декабрь']
AI_LABEL = 'Контент, сгенерированный ИИ'
AI_JS = """(lbl)=>{const all=[...document.querySelectorAll('input.Switch__input')];const el=[...document.querySelectorAll('span,div,p')].find(e=>e.children.length==0&&e.textContent.trim()==lbl);if(!el)return 'nolabel';let c=el;for(let i=0;i<8;i++){c=c.parentElement;const s=c.querySelector('input.Switch__input');if(s)return [all.indexOf(s), s.checked];}return 'noswitch'}"""


def logged_in(pg):
    pg.goto('https://www.tiktok.com/tiktokstudio/upload?from=webapp', timeout=60000); time.sleep(6)
    return 'login' not in pg.url


def close_modals(pg):
    for t in ['Разрешить', 'Включить', 'Понятно']:
        b = pg.locator('.TUXModal-overlay button', has_text=t)
        if b.count():
            try: b.last.click(timeout=2000); time.sleep(1)
            except Exception: pass
    try: pg.get_by_role('button', name='Понятно').first.click(timeout=1000); time.sleep(0.5)
    except Exception: pass

GEN = ['января', 'февраля', 'марта', 'апреля', 'мая', 'июня', 'июля', 'августа', 'сентября', 'октября', 'ноября', 'декабря']


def new_ui(pg):
    """02.11 TikTok сменил выбор даты/времени: вместо полей ввода — комбобоксы «Select date/time» (старый код остаётся для старого вида)"""
    return pg.locator('input.TUXTextInputCore-input').count() == 0 and pg.get_by_role('combobox', name='Select date').count() > 0


def pick_date_new(pg, t):
    pg.get_by_role('combobox', name='Select date').click(); time.sleep(1)
    day = pg.locator(f'button.DatePicker__day[aria-label*="{t.day} {GEN[t.month - 1]} {t.year}"]')
    for _ in range(3):
        if day.count(): break
        pg.get_by_role('button', name='Next month').click(); time.sleep(0.6)
    day.first.click(); time.sleep(0.8)


def pick_time_new(pg, t):
    pg.get_by_role('combobox', name='Select time').click(); time.sleep(1)
    for lbl in (f'Hours {t.hour:02d}', f'Minutes {t.minute:02d}'):
        it = pg.locator(f'button.TimePicker__item[aria-label="{lbl}"]').first
        it.scroll_into_view_if_needed(); it.click(); time.sleep(0.6)
    pg.keyboard.press('Escape'); time.sleep(0.5)


def picked(pg):
    """(дата, время) как в старых полях: ('2026-11-02', '13:10')"""
    if not new_ui(pg):
        vals = pg.locator('input.TUXTextInputCore-input')
        return (vals.nth(1).input_value(), vals.nth(0).input_value())
    d = pg.get_by_role('combobox', name='Select date').locator('.Picker__value').inner_text().split()   # «2 нояб 2026»
    m = next(i for i, g in enumerate(GEN) if g[:3] == d[1][:3].lower()) + 1
    return (f'{d[2]}-{m:02d}-{int(d[0]):02d}', pg.get_by_role('combobox', name='Select time').locator('.Picker__value').inner_text().strip())


def pick_date(pg, t):
    if new_ui(pg): return pick_date_new(pg, t)
    pg.locator('input.TUXTextInputCore-input').nth(1).click(); time.sleep(1)
    for _ in range(3):
        if pg.locator('.calendar-wrapper .month-title').inner_text().strip() == MONTHS[t.month - 1]: break
        pg.locator('.calendar-wrapper .arrow').nth(1).click(); time.sleep(0.6)
    days = pg.locator('.calendar-wrapper span.day', has_text=str(t.day))
    cands = [d for d in days.all() if d.inner_text().strip() == str(t.day)]
    (cands[-1] if t.day >= 15 else cands[0]).click(); time.sleep(0.8)


def pick_time(pg, t):
    if new_ui(pg): return pick_time_new(pg, t)
    pg.locator('input.TUXTextInputCore-input').nth(0).click(); time.sleep(1)
    for side, val in (('left', f'{t.hour:02d}'), ('right', f'{t.minute:02d}')):
        it = pg.locator(f'.tiktok-timepicker-time-picker-container:not(.tiktok-timepicker-invisible) span.tiktok-timepicker-{side}', has_text=val).first
        it.scroll_into_view_if_needed(); it.click(); time.sleep(0.6)
    pg.keyboard.press('Escape'); time.sleep(0.5)


def upload(pg, video, caption, when):
    """when=None → сразу в эфир (14.11, режим live_slots), иначе отложенная публикация"""
    t = when.astimezone() if when else None
    if t and t.minute % 5:                     # в часах TikTok минуты шагом 5
        raise ValueError('время TikTok должно быть кратно 5 минутам')
    pg.goto('https://www.tiktok.com/tiktokstudio/upload?from=webapp', timeout=60000)
    pg.wait_for_selector('input[type=file]', state='attached', timeout=40000)
    pg.locator('input[type=file]').first.set_input_files(video, timeout=300000)   # 31.10: ПК под нагрузкой — передача файла >30 с
    pg.wait_for_selector('[contenteditable=true]', timeout=90000); time.sleep(4)
    close_modals(pg)
    pg.locator('[contenteditable=true]').first.click()
    pg.keyboard.press('Control+A'); pg.keyboard.press('Delete'); time.sleep(0.5)
    text = ' '.join(w for w in caption.split() if not w.startswith('#'))
    tags = [w[1:] for w in caption.split() if w.startswith('#')][:6]
    pg.keyboard.insert_text(text + ' ')
    for tag in tags:                           # «#тег» + пробел закрывает подсказку
        pg.keyboard.type('#' + tag, delay=40); time.sleep(1.2); pg.keyboard.press('Space'); time.sleep(0.4)
    pg.keyboard.press('Escape')
    if t:
        pg.get_by_text('Запланировать', exact=True).first.click(); time.sleep(1.5)
        close_modals(pg)
        pick_date(pg, t); pick_time(pg, t)
    try:
        sm = pg.get_by_text('Показать больше').first
        if sm.count(): sm.click(); time.sleep(1)
    except Exception: pass
    try:
        r = pg.evaluate(AI_JS, AI_LABEL)
        if isinstance(r, list) and not r[1]:
            pg.locator('input.Switch__input').nth(r[0]).click(force=True); time.sleep(1.5)
            for b in ['Включить', 'Подтвердить', 'Понятно']:
                bt = pg.locator('.TUXModal-overlay button', has_text=b)
                if bt.count(): bt.last.click(); time.sleep(1)
    except Exception as e:
        log('  TT: отметка ИИ:', str(e)[:80])
    if t:
        got = picked(pg)
        want = (t.strftime('%Y-%m-%d'), t.strftime('%H:%M'))
        if got != want:
            raise RuntimeError(f'TikTok: дата/время не выставились: {got} вместо {want}')
    btn = pg.locator('button[data-e2e=post_video_button]' + ('' if not t else ', button:has-text("Запланировать")')).last
    for _ in range(120):
        if btn.is_enabled() and btn.get_attribute('aria-disabled') != 'true': break
        time.sleep(2)
    btn.click(); time.sleep(6)
    close_modals(pg)
    for _ in range(3):                         # «Продолжить публикацию? Видео ещё проверяется…» → Опубликовать (= в отложенные)
        b = pg.locator('.TUXModal-overlay button, [role=dialog] button').filter(has_text=re.compile('^(Опубликовать|Запланировать)$'))
        if b.count():
            b.last.click(); time.sleep(6)
    key = text[:40]                            # проверяем, что ролик правда появился в списке публикаций
    for _ in range(6):                         # список показывает только ~7 самых дальних — ищем через поиск
        pg.goto('https://www.tiktok.com/tiktokstudio/content', timeout=60000); time.sleep(10)
        if key[:30] in pg.inner_text('body'):
            return True
        try:
            s = pg.locator('input[placeholder*="Поиск"], input[placeholder*="Search"]').first
            s.fill(key[:30]); s.press('Enter'); time.sleep(8)
            if key[:30] in pg.inner_text('body'):
                return True
        except Exception as e:
            log('  TT: поиск в списке:', str(e)[:80])
        time.sleep(20)
    raise RuntimeError('TikTok: ролика нет в списке публикаций после загрузки')
