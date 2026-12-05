# Эффекты поверх ролика: эмодзи-частицы (дождь денег, огонь, взрыв мозга, сердечки, смех, искры) — прозрачный .mov,
# накладывается в edit.py на нужном слове вместе со звуком. Кадры рисует Pillow (цветные эмодзи Segoe UI Emoji).
import math, os, random, subprocess
from PIL import Image, ImageDraw, ImageFont

FONT = r'C:\Windows\Fonts\seguiemj.ttf'
FPS, W, H = 30, 1080, 1920
# вид → (эмодзи, движение, длительность с, звук из библиотеки Лайт)
KINDS = {
    'money':  ('💸💵💰', 'rain', 1.8, 'money'),
    'fire':   ('🔥', 'rise', 1.5, 'fire'),
    'mind':   ('🤯', 'pop', 1.2, 'mind'),
    'hearts': ('❤️💖', 'rise', 1.6, 'love'),
    'laugh':  ('😂🤣', 'pop', 1.3, 'laugh'),
    'spark':  ('✨⭐', 'burst', 1.2, 'magic'),
    'wow':    ('😱', 'pop', 1.2, 'suspense'),
    'check':  ('✅', 'pop', 1.0, 'notification'),
}
_cache = {}


def _emoji(ch, size):
    k = (ch, size)
    if k not in _cache:
        f = ImageFont.truetype(FONT, 109)        # Segoe UI Emoji рисует цветом только на 109 px — потом масштабируем
        im = Image.new('RGBA', (150, 150), (0, 0, 0, 0))
        ImageDraw.Draw(im).text((75, 75), ch, font=f, embedded_color=True, anchor='mm')
        im = im.crop(im.getbbox() or (0, 0, 150, 150))
        _cache[k] = im.resize((size, int(size * im.height / im.width)), Image.LANCZOS)
    return _cache[k]


def _ease(x):
    return 1 - (1 - x) ** 3


def render(kind, out, seed=0, cy=760):
    """Рисует эффект в прозрачный .mov; cy — высота «центра» эффекта (над субтитрами)"""
    chars, motion, dur, _ = KINDS[kind]
    chars = [c for c in chars if c not in '\ufe0f']
    rnd = random.Random(seed)
    n = int(dur * FPS)
    if motion == 'rain':                         # сверху падают и вращаются
        parts = [dict(ch=rnd.choice(chars), x=rnd.uniform(60, W - 60), y0=rnd.uniform(-600, -80), v=rnd.uniform(900, 1500),
                      s=rnd.randint(90, 150), rot=rnd.uniform(-200, 200), r0=rnd.uniform(-30, 30), t0=rnd.uniform(0, 0.5)) for _ in range(18)]
    elif motion == 'rise':                       # снизу поднимаются, качаясь
        parts = [dict(ch=rnd.choice(chars), x=rnd.uniform(80, W - 80), y0=H + rnd.uniform(0, 300), v=rnd.uniform(700, 1100),
                      s=rnd.randint(90, 160), amp=rnd.uniform(20, 60), r0=0, rot=0, t0=rnd.uniform(0, 0.5)) for _ in range(14)]
    elif motion == 'burst':                      # разлетаются из центра
        parts = [dict(ch=rnd.choice(chars), x=W / 2, y0=cy, a=rnd.uniform(0, 2 * math.pi), v=rnd.uniform(400, 900),
                      s=rnd.randint(60, 120), r0=0, rot=rnd.uniform(-180, 180), t0=0) for _ in range(16)]
    else:                                        # pop: одно крупное эмодзи выпрыгивает и чуть качается
        parts = [dict(ch=chars[0], x=rnd.choice([W * 0.28, W * 0.72]), y0=cy - 120, s=300, r0=rnd.uniform(-12, 12), rot=0, t0=0)]
    tmp = out + '_f'
    os.makedirs(tmp, exist_ok=True)
    for f in range(n):
        t = f / FPS
        fade = min(1.0, (dur - t) / 0.3)
        im = Image.new('RGBA', (W, H), (0, 0, 0, 0))
        for p in parts:
            tt = t - p['t0']
            if tt < 0:
                continue
            if motion == 'rain':
                x, y, s, r = p['x'], p['y0'] + p['v'] * tt, p['s'], p['r0'] + p['rot'] * tt
            elif motion == 'rise':
                x, y, s, r = p['x'] + p['amp'] * math.sin(tt * 5), p['y0'] - p['v'] * tt, p['s'], 0
            elif motion == 'burst':
                d = p['v'] * _ease(min(1, tt / 0.8))
                x, y, s, r = p['x'] + d * math.cos(p['a']), p['y0'] + d * math.sin(p['a']) + 300 * tt * tt, p['s'], p['rot'] * tt
            else:
                k = 1.25 * _ease(min(1, tt / 0.18)) if tt < 0.18 else 1 + 0.25 * math.exp(-(tt - 0.18) * 9) * math.cos((tt - 0.18) * 30)
                x, y, s, r = p['x'], p['y0'], max(2, int(p['s'] * k)), p['r0'] + 6 * math.sin(tt * 8)
            e = _emoji(p['ch'], int(s)).rotate(r, expand=True, resample=Image.BICUBIC)
            if fade < 1:
                e = e.copy(); e.putalpha(e.getchannel('A').point(lambda a: int(a * max(0, fade))))
            px, py = int(x - e.width / 2), int(y - e.height / 2)
            if 0 <= px <= W - e.width and 0 <= py <= H - e.height:
                im.alpha_composite(e, (px, py))
            elif -e.width < px < W and -e.height < py < H:      # частично за краем — обрезаем сами (alpha_composite не умеет)
                c = e.crop((max(0, -px), max(0, -py), min(e.width, W - px), min(e.height, H - py)))
                im.alpha_composite(c, (max(0, px), max(0, py)))
        im.save(os.path.join(tmp, f'{f:03d}.png'))
    subprocess.run(['ffmpeg', '-y', '-v', 'error', '-framerate', str(FPS), '-i', os.path.join(tmp, '%03d.png'),
                    '-c:v', 'qtrle', '-pix_fmt', 'argb', out], check=True)
    for x in os.listdir(tmp):
        os.remove(os.path.join(tmp, x))
    os.rmdir(tmp)
    return out, dur


if __name__ == '__main__':                       # проба: python fx.py money → fx_money.mov
    import sys
    k = sys.argv[1] if len(sys.argv) > 1 else 'money'
    print(render(k, f'fx_{k}.mov', 1))


from config import path as cfg_path
ICON = os.path.join(os.path.dirname(os.path.abspath(__file__)), cfg_path('badge_icon', 'assets/host_icon.png'))
BADGE_Y = 150                                    # плашка стоит вверху кадра (низ — субтитры и интерфейс площадок)


def badge(style, phrase, site, dur, out):
    """Анимированная плашка VideoRils (neon/fire/glass/sticker/ticker) с иконкой ведущей → прозрачный .mov 1080x330"""
    import sys
    sys.path.insert(0, cfg_path('promo_badge_dir'))   # внешний модуль анимированных плашек
    import promo_badge as pb
    p = pb._make(style if style in pb.STYLES else 'neon', [phrase], site, ICON if os.path.exists(ICON) else '')
    pr = subprocess.Popen(['ffmpeg', '-y', '-v', 'error', '-f', 'rawvideo', '-pix_fmt', 'rgba', '-s', f'{pb.CW}x{pb.CH}', '-r', str(FPS),
                           '-i', '-', '-c:v', 'qtrle', '-pix_fmt', 'argb', out], stdin=subprocess.PIPE)
    for i in range(int(dur * FPS) + 1):
        pr.stdin.write(p.frame(i / FPS).convert('RGBA').tobytes())
    pr.stdin.close()
    if pr.wait() != 0:
        raise RuntimeError('плашка не собралась')
    return out
