# YouTube Shorts канала Host: загрузка с отложенной публикацией (YouTube Studio, Chrome соцсетей :9335)
import re, time
import datetime as dt
from pilot_common import log
from config import ids

CH = ids('yt_channel_ru')
MON = ['янв.', 'февр.', 'мар.', 'апр.', 'мая', 'июн.', 'июл.', 'авг.', 'сент.', 'окт.', 'нояб.', 'дек.']


CH_EN = ids('yt_channel_en')                     # US-канал, Chrome :9336, Studio на английском


def logged_in(pg, ch=CH):
    pg.goto(f'https://studio.youtube.com/channel/{ch}', timeout=60000); time.sleep(6)
    return 'studio.youtube.com' in pg.url


def upload(pg, video, title, desc, when, ch=CH, en=False):
    """when — datetime с часовым поясом; время вводится в часовом поясе этого ПК. en — Studio на английском (US-канал)"""
    pg.goto(f'https://studio.youtube.com/channel/{ch}/videos/upload?d=ud', timeout=60000)
    pg.wait_for_selector('input[type=file]', state='attached', timeout=40000)
    pg.locator('input[type=file]').first.set_input_files(video, timeout=300000)   # 31.10: ПК под нагрузкой — передача файла >30 с
    pg.wait_for_selector('#title-textarea #textbox', timeout=60000); time.sleep(3)
    if pg.get_by_text('Достигнут дневной лимит').count() or pg.get_by_text('daily upload limit').count():
        raise RuntimeError('дневной лимит загрузок YouTube')
    pg.locator('#title-textarea #textbox').click(); pg.keyboard.press('Control+A'); pg.keyboard.type(title[:100])
    pg.locator('#description-textarea #textbox').click(); pg.keyboard.press('Control+A'); pg.keyboard.press('Delete')   # шаблон описания канала — стираем
    pg.keyboard.type(desc)
    pg.locator('tp-yt-paper-radio-button[name="VIDEO_MADE_FOR_KIDS_NOT_MFK"]').click()
    try:                                       # «Изменённый / синтетический контент»: Да (аватар — ИИ)
        pg.locator('#toggle-button').first.click(); time.sleep(1.5)
        pg.locator('tp-yt-paper-radio-button[name="VIDEO_HAS_ALTERED_CONTENT_YES"]').first.click(timeout=5000)
    except Exception as e:
        log('  YT: отметка ИИ-контента не найдена:', str(e)[:80])
    for _ in range(3):
        pg.locator('#next-button').click(); time.sleep(2)
    t = when.astimezone()                      # локальное время ПК
    # 27.11: слот уже прошёл (ПК был выключен / ролик опоздал) — YouTube «Указать время в прошлом нельзя», кнопка серая и ролик не выходил.
    # Ставим на ближайшие 15 минут, минимум +20 мин от сейчас
    _min = dt.datetime.now().astimezone() + dt.timedelta(minutes=20)
    if t < _min:
        t = (_min + dt.timedelta(minutes=14)).replace(second=0, microsecond=0); t = t - dt.timedelta(minutes=t.minute % 15)
        log('  YT: время слота уже прошло — ставлю на', t.strftime('%d.%m %H:%M'))
    pg.locator('#second-container-expand-button').click(); time.sleep(1.5)
    pg.locator('#datepicker-trigger').click(); time.sleep(1)
    di = pg.locator('ytcp-date-picker tp-yt-paper-input input').first
    di.fill(t.strftime(f'%b {t.day}, %Y') if en else f'{t.day} {MON[t.month - 1]} {t.year} г.'); di.press('Enter'); time.sleep(1)
    ti = pg.locator('#time-of-day-container input').first
    ti.fill(t.strftime('%I:%M %p').lstrip('0') if en else t.strftime('%H:%M')); ti.press('Enter'); time.sleep(1)
    if en:                                     # английский Studio сам переводит ввод — проверяем, что встало именно наше время
        log('  YT EN: дата/время в форме:', di.input_value(), ti.input_value())
    btn = pg.locator('#done-button')
    for _ in range(300):
        if btn.get_attribute('aria-disabled') != 'true': break
        time.sleep(2)
    btn.click(); time.sleep(4)
    for _ in range(30):
        ok = pg.get_by_role('button', name=re.compile(r'^\s*(OK|ОК|Got it)\s*$'))   # «ОК» в русском интерфейсе — кириллицей
        for i in range(ok.count()):
            try:
                if ok.nth(i).is_visible(): ok.nth(i).click(timeout=3000); time.sleep(3); break
            except Exception: pass
        close = pg.locator('ytcp-video-share-dialog #close-button, ytcp-uploads-still-processing-dialog #close-button')
        if close.count() and close.first.is_visible():
            close.first.click(); time.sleep(2)
        if not pg.locator('ytcp-uploads-dialog #done-button').is_visible():
            return True
        time.sleep(2)
    raise RuntimeError('YouTube не подтвердил отложенную публикацию')


def pin_comment(pg, vid, text, who=ids('yt_comment_handle')):
    """Закреплённый комментарий под вышедшим роликом (в Shorts его видят чаще описания). Пишем только от имени канала Host"""
    pg.goto(f'https://www.youtube.com/watch?v={vid}', timeout=60000); time.sleep(6)
    pg.locator('#avatar-btn').first.click(); time.sleep(2)
    me = pg.locator('ytd-active-account-header-renderer').first.inner_text()
    pg.keyboard.press('Escape')
    if who not in me:
        raise RuntimeError(f'в браузере не тот канал: {me.splitlines()[0][:40]}')
    for _ in range(10):                        # блок комментариев подгружается при прокрутке
        if pg.locator('#simplebox-placeholder').count(): break
        pg.mouse.wheel(0, 700); time.sleep(2)
    pg.locator('#simplebox-placeholder').click(); time.sleep(1)
    pg.locator('#contenteditable-root').first.fill(text); time.sleep(1)
    pg.locator('ytd-commentbox #submit-button').click(); time.sleep(5)
    pin(pg)


def pin(pg):
    """Закрепить верхний комментарий (свой свежий) на открытой странице ролика"""
    c = pg.locator('ytd-comment-thread-renderer').first
    c.hover(); time.sleep(1)
    c.locator('#action-menu button').first.click(timeout=8000); time.sleep(2)
    pg.locator('tp-yt-iron-dropdown yt-formatted-string', has_text=re.compile(r'^\s*(Закрепить|Pin)\s*$')).first.click(timeout=8000); time.sleep(2)
    pg.locator('yt-confirm-dialog-renderer #confirm-button, tp-yt-paper-dialog #confirm-button').first.click(timeout=8000); time.sleep(3)
    if not pg.get_by_text(re.compile('Закреплено|Pinned by')).count():
        raise RuntimeError('комментарий не закрепился')
