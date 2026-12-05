# Скачать готовое видео из HeyGen (проекты) по названию: python hg_download.py "Название" in/x.mp4
# Chrome автопилота (CDP :9334), экран с масштабом 125%
import sys, time
from playwright.sync_api import sync_playwright

title, dst = sys.argv[1], sys.argv[2]
with sync_playwright() as p:
    ctx = p.chromium.connect_over_cdp('http://127.0.0.1:9334').contexts[0]
    pg = next(x for x in ctx.pages if 'heygen.com' in x.url)
    pg.goto('https://app.heygen.com/projects'); time.sleep(8)
    card = pg.get_by_text(title, exact=True).first
    card.scroll_into_view_if_needed()
    box = card.locator('xpath=ancestor::div[.//img or .//video][1]').first
    box.hover(); time.sleep(1)
    box.locator('button').filter(has=pg.locator('svg')).last.click(); time.sleep(2)
    pg.get_by_role('menuitem', name='Download').click(); time.sleep(3)
    with pg.expect_download(timeout=300000) as d:
        pg.locator('[role=dialog][data-state=open]').get_by_role('button', name='Скачать').click()
    d.value.save_as(dst)
    pg.keyboard.press('Escape')
    print('saved', dst)
