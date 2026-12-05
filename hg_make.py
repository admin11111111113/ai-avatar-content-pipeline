# HeyGen через браузер (без API): шаблон-проект с нужным образом → новый текст → «Сгенерировать» → ждём → скачиваем
#   python hg_make.py <template_url> "Название" text.txt in/x.mp4
import os, re, sys, time
from playwright.sync_api import sync_playwright
from pilot_common import heygen_ctx, log, snap


def _page(ctx):
    return next((x for x in ctx.pages if 'heygen.com' in x.url), None) or ctx.new_page()


ENGINE = 'Аватар III'                            # ПРАВИЛО: всегда Аватар III (дёшево); другой движок — не генерируем


def dismiss_promo(pg):
    """Рекламные окна HeyGen («Познакомьтесь с Avatar 6» — 07.11 перекрыло выбор образа). Жмём ТОЛЬКО «Сохранить текущую модель»
    (движок остаётся Аватар III); «Попробовать…» не трогаем никогда"""
    for t in ('Сохранить текущую модель', 'Keep current model'):
        b = pg.get_by_text(t, exact=True)
        if b.count() and b.first.is_visible():
            b.first.click(); time.sleep(2); log('HeyGen: закрыл рекламу нового аватара (оставил текущую модель)'); return


def ensure_engine(pg):
    dismiss_promo(pg)
    body = pg.inner_text('body')
    if 'Движок движения' not in body:            # открыта подпанель «Изменить Голос» — назад
        _back(pg, 'Изменить Голос'); body = pg.inner_text('body')
    if 'Движок движения' not in body:            # панель аватара закрыта — жмём по аватару в превью сцены
        cv = [c for c in pg.locator('canvas').all() if c.bounding_box() and c.bounding_box()['width'] < 600]
        bb = cv[0].bounding_box()
        pg.mouse.click(bb['x'] + bb['width'] / 2, bb['y'] + bb['height'] / 2); time.sleep(2)
        body = pg.inner_text('body')
        if 'Движок движения' not in body:
            raise RuntimeError('не открылась панель аватара HeyGen')
    cur = re.search(r'Движок движения\s*\n\s*([^\n]+)', body)
    if cur and cur.group(1).strip() == ENGINE:
        log('HeyGen: движок', ENGINE, '✓'); return
    pg.get_by_text(cur.group(1).strip(), exact=True).first.click(); time.sleep(2)
    pg.locator('[role=option],[role=menuitem]').filter(has_text=ENGINE).first.click(); time.sleep(3)
    cur = re.search(r'Движок движения\s*\n\s*([^\n]+)', pg.inner_text('body'))
    if not cur or cur.group(1).strip() != ENGINE:
        raise RuntimeError(f'не удалось включить {ENGINE} — генерацию не запускаю')
    log('HeyGen: движок переключён на', ENGINE)


SPEED = '1.3'                                    # скорость голоса в самом HeyGen: ролик короче → кредитов меньше (не ускоряем после)


def ensure_speed(pg, want=SPEED):
    sl = pg.locator('[role=slider]').first
    if not (sl.count() and sl.is_visible()):     # открываем «Изменить Голос»: строка под заголовком «Голос»
        h = pg.get_by_text('Голос', exact=True).first.bounding_box()
        pg.mouse.click(h['x'] + 150, h['y'] + h['height'] / 2 + 44); time.sleep(3)
        sl = pg.locator('[role=slider]').first
    for _ in range(12):
        v = sl.get_attribute('aria-valuenow')
        if v == want:
            break
        sl.focus(); pg.keyboard.press('ArrowRight' if float(v) < float(want) else 'ArrowLeft'); time.sleep(1.5)
        b = pg.get_by_role('button', name='Подтвердить')   # «Действие удалит предпросмотр аватара» — да
        if b.count() and b.first.is_visible():
            b.first.click(); time.sleep(2)
    if sl.get_attribute('aria-valuenow') != want:
        raise RuntimeError(f'не удалось выставить скорость голоса {want} — генерацию не запускаю')
    log('HeyGen: скорость голоса', want, '✓')
    pg.keyboard.press('Escape'); time.sleep(1)


LOOK = 'My Digital Twin Podcasting'               # образ, если аватара в шаблоне не оказалось


def add_avatar(pg, look=LOOK):
    """Аватар пропал со сцены — возвращаем сами (Мои аватары → My Digital Twin → образ)"""
    pg.get_by_text('Добавить аватара', exact=True).first.click(); time.sleep(4)
    d = pg.locator('[role=dialog][data-state=open]')
    d.get_by_text('My Digital Twin', exact=True).first.click(); time.sleep(4)
    el = d.get_by_text(look, exact=True).first
    el.scroll_into_view_if_needed(); bb = el.bounding_box()
    pg.mouse.click(bb['x'] + bb['width'] / 2, bb['y'] - 120); time.sleep(4)   # подпись перекрыта — жмём в картинку образа
    log('HeyGen: аватар возвращён на сцену —', look)


# образы клона по порядку плиток в HeyGen (имена повторяются — поэтому (подпись, какая по счёту)).
# «My Digital Twin» без суффикса — исходный (необработанный) облик-заготовка, его НЕ берём никогда (правило проекта).
LOOKS = [('My Digital Twin in Green', 0), ('My Digital Twin Podcasting', 0), ('My Digital Twin in office', 0), ('My Digital Twin at coffee', 0),
         ('My Digital Twin at desk', 0), ('My Digital Twin in office', 1), ('My Digital Twin in Office', 0), ('My Digital Twin at work', 0),
         ('My Digital Twin at coffee', 1), ('My Digital Twin podcasting', 0), ('My Digital Twin podcasting live', 0), ('My Digital Twin on sofa', 0),
         ('My Digital Twin with matcha', 0), ('My Digital Twin in office', 2), ('My Digital Twin Podcaster', 0), ('My Digital Twin Podcaster', 1)]


def _back(pg, heading):
    """Закрыть боковую подпанель HeyGen стрелкой «←» слева от её заголовка (Escape её больше не закрывает)"""
    h = pg.get_by_text(re.compile('^' + heading + '$', re.I))
    if h.count() and h.first.is_visible():
        bb = h.first.bounding_box(); pg.mouse.click(bb['x'] - 20, bb['y'] + bb['height'] / 2); time.sleep(2)


def set_look(pg, look):
    """Сменить образ аватара в шаблоне (панель справа → плитка образа → «Подтвердить»)"""
    name, occ = look
    dismiss_promo(pg)
    body = pg.inner_text('body')
    m = re.search(r'Аватар\nMy Digital Twin\n([^\n]+)', body)
    if not m:
        raise RuntimeError('не вижу панель аватара в HeyGen')
    if m.group(1) == name and not occ:         # уже стоит — окно выбора не открываем (повторный клик его не закрывает)
        log('HeyGen: образ ✓', name, '(уже стоял)'); return
    pg.get_by_text(m.group(1), exact=True).first.click(); time.sleep(4)          # открыть выбор образа
    dismiss_promo(pg)
    el = pg.get_by_text(name, exact=True).nth(occ)
    tile = el.locator('xpath=ancestor::*[.//img][1]')                             # плитки разной высоты — жмём саму плитку образа
    tile.scroll_into_view_if_needed(); time.sleep(1)
    bb = tile.bounding_box()
    pg.mouse.click(bb['x'] + bb['width'] / 2, bb['y'] + bb['height'] * 0.35); time.sleep(4)
    b = pg.get_by_role('button', name='Подтвердить')
    if b.count() and b.first.is_visible():
        b.first.click(); time.sleep(4)
    m = re.search(r'Аватар\nMy Digital Twin\n([^\n]+)', pg.inner_text('body'))
    if not m:                                  # выбор образа ещё открыт (жали уже выбранный образ) — назад стрелкой
        _back(pg, 'Выбрать Аватара И Образ')
        m = re.search(r'Аватар\nMy Digital Twin\n([^\n]+)', pg.inner_text('body'))
    if not m or m.group(1) != name:
        raise RuntimeError(f'образ не сменился: {m.group(1) if m else "?"}')
    if m.group(1) == 'My Digital Twin':
        raise RuntimeError('выбран исходный облик-заготовка — запрещено')
    log('HeyGen: образ ✓', name, f'#{occ + 1}' if occ else '')


class NoLogin(RuntimeError):
    pass


def relogin():
    """Окно посреди экрана: войдите в HeyGen и нажмите ОК"""
    from pilot_common import ask_login
    with sync_playwright() as p:
        pg = _page(heygen_ctx(p))
        ok = ask_login('heygen', pg)
        if ok:
            pg.goto('https://app.heygen.com/home', timeout=90000); time.sleep(6)
            ok = 'login' not in pg.url and not pg.get_by_text('Продолжить через Google').count()   # 15.11: вход — окном поверх страницы
        return ok


def open_template(pg, template):
    if 'app.heygen.com/login' in pg.url or 'signin' in pg.url:
        raise NoLogin('нет входа в HeyGen — войдите в HeyGen в Chrome автопилота')
    pg.goto(template, timeout=90000)
    for _ in range(60):                          # ждём, пока проект догрузится (иначе панель на миг пишет «Нет аватара»)
        time.sleep(1)
        if 'login' in pg.url or pg.get_by_text('Продолжить через Google').count():   # 15.11: HeyGen показывает вход окном поверх страницы, адрес без «login»
            raise NoLogin('нет входа в HeyGen — войдите в HeyGen в Chrome автопилота')
        b = pg.get_by_role('button', name='Редактировать здесь')   # «Черновик открыт в другой вкладке» — забираем себе
        if b.count() and b.first.is_visible():
            b.first.click(); time.sleep(3)
        ce = pg.locator('[contenteditable=true]')
        if ce.count() and len(ce.first.inner_text().strip()) > 5:
            break
    time.sleep(4)
    b = pg.get_by_role('button', name='Редактировать здесь')     # окно может всплыть и после загрузки
    if b.count() and b.first.is_visible():
        b.first.click(); time.sleep(3)
    dismiss_promo(pg)


def proj_credits(pg, word):
    """«N кредитов» на карточке шаблон-проекта (счётчик растёт с КАЖДЫМ рендером) — первая карточка, чьё название начинается с word"""
    pg.goto('https://app.heygen.com/projects', timeout=90000)
    for _ in range(20):
        time.sleep(3)
        m = re.search(r'\n' + re.escape(word) + r'[^\n]*\n[^\n]*(?:назад|сейчас)[^\n]*\n(?:[^\n]*\n){0,4}?\s*([\d\s]+?)\s*кредит', pg.inner_text('body'))
        if m:
            return int(re.sub(r'\D', '', m.group(1)))
    return None


def generate(pg, template, title, text, look=None):
    try:                                         # 17.11: до/после — так видно, запустился ли рендер (название меняется и без него)
        before = proj_credits(pg, title.split()[0])
    except Exception:
        before = None
    open_template(pg, template)
    if look:
        set_look(pg, look)
    if 'Нет аватара' in pg.inner_text('body'):
        add_avatar(pg)
    for k in range(3):                           # 17.11: сразу после прошлого рендера редактор иногда не берёт текст (L2en №9) — перезагрузка и ещё раз
        box = pg.locator('[contenteditable=true]').first   # поле сценария: выделяем только его текст и заменяем (без Delete —
        pg.evaluate("""e=>{e.focus();const r=document.createRange();r.selectNodeContents(e);
            const s=getSelection();s.removeAllRanges();s.addRange(r);}""", box.element_handle())   # он удалял аватара со сцены)
        time.sleep(0.5)
        pg.keyboard.insert_text(text); time.sleep(4)
        body = pg.inner_text('body')
        if text[:25] in body:
            break
        if k < 2:
            log('HeyGen: текст не встал — перезагружаю проект и пробую ещё раз')
            time.sleep(10); open_template(pg, template)
            if look:
                set_look(pg, look)
    else:
        raise RuntimeError('текст не вставился в HeyGen')
    log('HeyGen: текст вставлен ✓', f'{len(text.split())} слов')
    if 'Нет аватара' in body:
        add_avatar(pg)
        if 'Нет аватара' in pg.inner_text('body'):
            raise RuntimeError('аватар не возвращается на сцену HeyGen')
    ensure_speed(pg)
    ensure_engine(pg)
    d = pg.locator('[role=dialog]').filter(has_text='Сгенерировать видео')
    for _ in range(3):                           # первое нажатие иногда только снимает фокус с панели
        if not d.count():                        # 16.11: окно уже открыто → кнопка под ним не кликается (таймаут 30 с, #95)
            pg.get_by_role('button', name='Сгенерировать').first.click(timeout=15000)
        for _ in range(8):                       # окно появляется с анимацией — не жмём Escape раньше времени
            time.sleep(1)
            if d.count(): break
        if d.count():
            break
        pg.keyboard.press('Escape'); time.sleep(1)
    else:
        raise RuntimeError('HeyGen: не открылось окно «Сгенерировать видео»')
    inp = d.locator('input').first
    inp.click(); pg.keyboard.press('Control+A'); pg.keyboard.type(title)
    for _ in range(3):                           # 17.11: нажатие «Отправить» иногда не доходит — окно остаётся, рендера нет (#97)
        d.get_by_role('button', name='Отправить').click()
        time.sleep(6)
        if not d.count() or '/projects' in pg.url:
            break
        log('HeyGen: окно «Сгенерировать видео» не закрылось — жму «Отправить» ещё раз')
    for _ in range(120):                         # настоящий запуск = HeyGen сам уходит на «Проекты» с прогрессом (бывает и через минуту)
        time.sleep(1)
        if '/projects' in pg.url:
            break
    else:                                        # не ушёл — смотрим сами: есть ли карточка с нашим названием и «% Готово»
        after = proj_credits(pg, title.split()[0])
        body = pg.inner_text('body')
        # 17.11: шаблон-проект переименовывается нашим названием и БЕЗ рендера (#97) → одного названия мало:
        # нужен прогресс «N% Готово» или выросший счётчик кредитов карточки (короткий ролик успевает дорендериться без прогресса)
        started = title.split(' — ')[0] + ' — ' in body and (re.search(r'\d+\s*% Готово', body) or (after > before if before is not None and after is not None else True))   # счётчик не прочитался — как раньше, по названию
        log(f'HeyGen: проверка запуска — кредиты карточки {before} → {after}')
        if not started:
            raise RuntimeError('HeyGen не принял генерацию (после «Отправить» рендер не появился в «Проектах»)')
    log('HeyGen: генерация запущена ✓ —', title)


def download(pg, title, dst, wait_min=40):
    """Ждём, пока ролик готов (в меню карточки появляется Download), и скачиваем.
    Шаблон-проект один на все ролики: пока идёт рендер, Download отдаёт ПРОШЛОЕ видео — такое отбрасываем по хешу"""
    import glob, hashlib, os, subprocess
    md5 = lambda f: hashlib.md5(open(f, 'rb').read()).hexdigest()
    old = {md5(f) for f in glob.glob(os.path.join(os.path.dirname(os.path.abspath(dst)), '*.mp4')) if os.path.abspath(f) != os.path.abspath(dst)}
    end = time.time() + wait_min * 60
    time.sleep(60)                               # рендер ~1–2 мин: раньше смысла смотреть нет
    while time.time() < end:
        pg.goto('https://app.heygen.com/projects', timeout=90000); time.sleep(8)
        card = pg.get_by_text(re.compile('^' + re.escape(title.split(' — ')[0]) + ' — ')).first   # HeyGen может подправить название
        if card.count():
            card.scroll_into_view_if_needed()
            box = None                           # 17.11: ближайший предок с img захватывал РЯД карточек → «⋮» соседней (L3ens1) → «отдал прошлое видео» 40 мин
            for k in range(1, 10):               # берём самого крупного предка, в котором ещё ОДНА карточка
                anc = card.locator(f'xpath=ancestor::div[{k}]').first
                try:
                    t = anc.inner_text(timeout=3000)
                except Exception:
                    break
                if t.count('назад') > 1 or t.count('Видео аватара') > 1 or re.search(r'\n(СЕГОДНЯ|ВЧЕРА|\d+ [А-Я]+ \d{4})', t):
                    break
                box = anc
            box = box or card.locator('xpath=ancestor::div[.//img or .//video][1]').first
            box.hover(); time.sleep(1)
            try:
                box.locator('button').filter(has=pg.locator('svg')).last.click(); time.sleep(2)
                item = pg.get_by_role('menuitem', name='Download')
                if item.count() and item.first.is_enabled():
                    item.first.click(); time.sleep(3)
                    with pg.expect_download(timeout=300000) as dl:
                        pg.locator('[role=dialog][data-state=open]').get_by_role('button', name='Скачать').click()
                    try:                         # 11.11: >50 МБ через CDP save_as режет файл — качаем прямо по ссылке HeyGen
                        import urllib.request, shutil as _sh
                        with urllib.request.urlopen(dl.value.url, timeout=600) as r, open(dst, 'wb') as f:
                            _sh.copyfileobj(r, f, 1 << 20)
                    except Exception as e:
                        log('HeyGen: по ссылке не скачалось —', str(e)[:80]); dl.value.save_as(dst)
                    try:
                        dl.value.delete()        # копия Chrome в «Загрузках» на диске C — не копим (C почти полон)
                    except Exception:
                        pass
                    pg.keyboard.press('Escape')
                    ok = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', dst],
                                        capture_output=True, text=True).stdout.strip()
                    if not ok:                   # копия Playwright бывает битой, а Chrome кладёт в «Загрузки» целый файл — берём его
                        os.remove(dst)
                        dl_dir = os.path.join(os.path.expanduser('~'), 'Downloads')
                        pref = re.sub(r'[\\/:*?"<>|]', '_', title)[:30]
                        fresh = sorted((f for f in glob.glob(os.path.join(dl_dir, '*.mp4'))
                                        if os.path.basename(f).replace(':', '_').startswith(pref) and time.time() - os.path.getmtime(f) < 900),
                                       key=os.path.getmtime, reverse=True)
                        for f in fresh:
                            if subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', f],
                                              capture_output=True, text=True).stdout.strip() and md5(f) not in old:
                                import shutil; shutil.copy2(f, dst); ok = True
                                log('HeyGen: взял целый файл из «Загрузок»'); break
                        if not ok:
                            log('HeyGen: скачалось не до конца — повторяю')
                            time.sleep(20); continue
                    # 13.11: Chrome ВСЕГДА кладёт копию в «Загрузки» на C (накопилось 107 шт/4,5 ГБ → C=0) — чистим всегда
                    _pref = re.sub(r'[\\/:*?"<>|]', '_', title)[:30]
                    for f in glob.glob(os.path.join(os.path.expanduser('~'), 'Downloads', '*.mp4')):
                        if os.path.basename(f).replace(':', '_').startswith(_pref) and time.time() - os.path.getmtime(f) < 3600:
                            try: os.remove(f)
                            except OSError: pass
                    if md5(dst) in old:
                        os.remove(dst); log('HeyGen: отдал прошлое видео — новый ещё рендерится, жду')
                        time.sleep(60); continue
                    log('HeyGen: скачано', dst)
                    return dst
                pg.keyboard.press('Escape')
            except Exception as e:
                log('HeyGen: ещё не готово', str(e)[:80])
        time.sleep(60)
    raise RuntimeError(f'HeyGen не отдал ролик за {wait_min} мин')


def make(template, title, text, dst, look=None):
    with sync_playwright() as p:
        pg = _page(heygen_ctx(p))
        mark = dst + '.submitted'                # рендер уже запущен (кредиты списаны) — повторно не генерируем, только скачиваем
        try:
            if not os.path.exists(mark):
                generate(pg, template, title, text, look)
                open(mark, 'w').close()
            download(pg, title, dst)
            os.remove(mark)
        except Exception as e:
            if 'не отдал ролик' in str(e) and os.path.exists(mark):   # 17.11: 40 мин только прошлое видео = рендер не стартовал (#97) — в след. раз генерируем заново
                os.remove(mark)
            snap(pg, 'heygen'); raise
    check_video(dst)
    return dst


def check_video(path):
    """Пустой (белый/чёрный) кадр = HeyGen отрисовал сцену без аватара"""
    import subprocess, tempfile, os
    from PIL import Image, ImageStat
    f = os.path.join(tempfile.gettempdir(), 'hg_check.jpg')
    subprocess.run(['ffmpeg', '-y', '-v', 'error', '-ss', '3', '-i', path, '-frames:v', '1', '-vf', 'scale=108:-2', f], check=True)
    sd = ImageStat.Stat(Image.open(f).convert('L')).stddev[0]
    if sd < 6:
        raise RuntimeError('HeyGen отдал пустой кадр без аватара')


def credits():
    """Остаток кредитов HeyGen (для окна программы); None — не удалось"""
    import re
    with sync_playwright() as p:
        ctx = heygen_ctx(p)
        pg = ctx.new_page()
        try:
            pg.goto('https://app.heygen.com/projects?nav=Usage+%26+History', timeout=90000); time.sleep(10)   # «Использование и история»
            if 'login' in pg.url:
                return 'login'
            for _ in range(10):                    # 15.11: страница грузится дольше 10 с — ждём до ~30 с
                m = re.search(r'Осталось:\s*(\d[\d\s]*\d|\d)', pg.inner_text('body'))   # «Кредиты · Осталось: 1168» в меню
                if m: return m.group(1).strip()
                time.sleep(2)
            return 'ok'
        finally:
            pg.close()


if __name__ == '__main__':
    make(sys.argv[1], sys.argv[2], open(sys.argv[3], encoding='utf-8').read().strip(), sys.argv[4])
