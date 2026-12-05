# Facebook Reels от имени Страницы канала (Chrome EN-канала :9336): загрузка → подпись → метка ИИ → «Запланировать» на то же
# время, что и YouTube (или сразу, если when=None). Время в форме Facebook — местное время ПК.
import datetime as dt, re, time

from config import ids
PAGE_ID = ids('fb_page_id')
PAGE_NAME = ids('fb_page_name')
MON = ['янв', 'фев', 'мар', 'апр', 'мая', 'июн', 'июл', 'авг', 'сен', 'окт', 'ноя', 'дек']


def fb_caption(caption):
    """YouTube-подпись → для Facebook: без #shorts, со своим #reels"""
    tags = ' '.join(t for t in re.findall(r'#\w+', caption) if t.lower() not in ('#shorts', '#youtubetips', '#youtubegrowth'))
    text = re.sub(r'#\w+', '', caption).strip()
    seen, out = set(), []
    for t in ('#reels ' + tags).split():
        if t.lower() not in seen: seen.add(t.lower()); out.append(t)
    return text + '\n\n' + ' '.join(out[:8])


def logged_in(pg):
    return any(c['name'] == 'c_user' for c in pg.context.cookies('https://www.facebook.com'))


def _pick_date(pg, ins, day):
    """Календарь Facebook: в сетке бывают дни соседних месяцев — пробуем каждое «day», пока поле не покажет нужную дату"""
    want = f'{day.day} {MON[day.month - 1]} {day.year}'
    for _ in range(2):                                     # текущий месяц, потом следующий
        ins.nth(0).click(); time.sleep(2)
        n = pg.get_by_text(str(day.day), exact=True).filter(visible=True).count()
        for k in range(n):
            if k: ins.nth(0).click(); time.sleep(2)
            pg.get_by_text(str(day.day), exact=True).filter(visible=True).nth(k).click(); time.sleep(1.5)
            if ins.nth(0).input_value().replace(' ', ' ').startswith(want):
                return
        ins.nth(0).click(); time.sleep(2)
        nxt = pg.locator('[aria-label*="лед"][role=button]:visible, [aria-label*="Next"][role=button]:visible')
        if not nxt.count(): break
        nxt.first.click(); time.sleep(1.5)
    raise RuntimeError(f'Facebook: не выбралась дата {want} (в поле: {ins.nth(0).input_value()})')


def in_library(pg, caption):
    """Ролик уже есть в «Библиотеке контента» (запланированные или опубликованные) — ищем по началу подписи"""
    key = re.sub(r'\s+', ' ', fb_caption(caption))[:35].strip().lower()
    for tab in ('Запланированные', 'Опубликованные'):
        pg.goto('https://www.facebook.com/professional_dashboard/content/content_library/', timeout=90000); time.sleep(10)
        pg.get_by_text(tab, exact=True).filter(visible=True).first.click(); time.sleep(8)
        if key in re.sub(r'\s+', ' ', pg.locator('body').inner_text()).lower():
            return True
    return False


def upload(pg, video, caption, when=None, log=print):
    if in_library(pg, caption):                            # уже выставлен (прошлый прогон не дождался подтверждения) — не дублируем
        log('  FB: ролик уже в библиотеке — повторно не заливаю'); return
    pg.goto('https://www.facebook.com/reels/create/', timeout=90000); time.sleep(10)
    if PAGE_NAME not in pg.locator('body').inner_text():
        raise RuntimeError(f'Facebook: браузер не от имени Страницы {PAGE_NAME} (переключитесь на Страницу)')
    pg.locator('input[type=file]').first.set_input_files(video, timeout=300000)   # 31.10: ПК под нагрузкой — передача файла >30 с
    nxt = pg.locator('[role=button]:visible').filter(has_text='Далее').last
    for _ in range(30):                                    # ждём, пока видео загрузится и «Далее» оживёт
        time.sleep(3)
        if nxt.count() and nxt.get_attribute('aria-disabled') != 'true' and pg.locator('video').count(): break
    pg.locator('[contenteditable=true][role=textbox]:visible').first.click()
    pg.keyboard.insert_text(fb_caption(caption)); time.sleep(2)
    nxt.click(); time.sleep(8)
    ai = pg.get_by_text('Добавить метку ИИ', exact=True).first.locator(
        'xpath=ancestor::div[.//input or .//*[@role="switch"]][1]').locator('input, [role=switch]')
    if not ai.first.is_checked():                          # ИИ-аватар → метка обязательна по правилам Meta
        ai.first.click(force=True); time.sleep(2)
    if not ai.first.is_checked():
        raise RuntimeError('Facebook: не включилась метка ИИ')
    if when is None:
        pg.locator('[role=button]:visible').filter(has_text='Опубликов').last.click()
    else:
        loc = when.astimezone()                            # форма — по местному времени ПК
        if loc.hour == 0 and loc.minute < 5:                # 00:xx форма Facebook не принимает (ставит своё) → 23:59 накануне
            loc -= dt.timedelta(minutes=loc.minute + 1)
        pg.locator('[role=button]:visible').filter(has_text='Запланировать').first.click(); time.sleep(4)
        ins = pg.locator('input[type=text]:visible')
        _pick_date(pg, ins, loc.date())
        ins.nth(1).click(); pg.keyboard.press('Control+A'); pg.keyboard.type(loc.strftime('%H%M'), delay=120)
        pg.keyboard.press('Tab'); time.sleep(2)
        got = [i.input_value().replace(' ', ' ') for i in ins.all()]
        log(f'  FB: дата/время в форме: {got[0]} {got[1]}')
        if got[1] != loc.strftime('%H:%M'):
            raise RuntimeError(f'Facebook: время не встало ({got[1]})')
        old = pg.locator('[role=button]:visible').filter(has_text='Запланировать на будущее')
        if old.count():
            old.first.click(); time.sleep(4)
        else:                                              # 25.11: новое окно «Настройки планирования» — радио уже выбрано, жмём «Готово»
            ok = [x for x in pg.get_by_role('button', name='Готово', exact=True).all() + pg.get_by_text('Готово', exact=True).all() if x.is_visible()]
            if not ok: raise RuntimeError('Facebook: нет кнопки «Готово» в окне планирования')
            ok[-1].click(); time.sleep(4)
        fin = pg.locator('[role=button]:visible').filter(has_text='Запланировать публикацию')
        if not fin.count():
            fin = pg.locator('[role=button]:visible').filter(has_text=re.compile(r'^\s*Запланировать\s*$'))
        fin.last.click()
    for _ in range(18):                                    # раньше после отправки Facebook уходил со страницы создания; с 28.10 остаётся на ней
        time.sleep(10)
        if 'reels/create' not in pg.url: break
    for _ in range(3):                                     # подтверждение — ролик появился в библиотеке контента
        if in_library(pg, caption): return
        time.sleep(30)
    raise RuntimeError('Facebook не подтвердил публикацию (в библиотеке ролика нет)')
