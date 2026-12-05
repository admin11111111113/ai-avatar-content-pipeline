# Полноэкранные вставки 1080x1920 — АНИМИРОВАННЫЕ: HTML с функцией render(t) → кадры (headless Chromium) → mp4
#   num   — цифра «выпрыгивает», заголовок выезжает
#   title — плашка + заголовок с подскоком
#   chat  — окно чата выезжает, промпт печатается, затем появляется ответ
import html, json, os, shutil, subprocess

W, H, FPS = 1080, 1920, 30
BASE = """<html><head><meta charset="utf-8"><style>
*{margin:0;box-sizing:border-box}
body{width:1080px;height:1920px;font-family:'Segoe UI',Arial,sans-serif;color:#fff;
 background:radial-gradient(circle at 30% 20%,#2b2350 0%,#14121f 55%,#0b0a12 100%);
 display:flex;flex-direction:column;align-items:center;justify-content:flex-start;padding-top:300px;overflow:hidden}
.num{font-size:380px;font-weight:900;line-height:1;background:linear-gradient(180deg,#ff9a6b,#ff4f7b);
 -webkit-background-clip:text;color:transparent;letter-spacing:-10px}
.title{font-size:118px;font-weight:800;text-align:center;padding:0 80px;line-height:1.1;margin-top:40px}
.sub{font-size:62px;color:#b9b3d6;text-align:center;padding:0 90px;margin-top:36px;line-height:1.25}
.pill{font-size:52px;font-weight:700;padding:14px 34px;border-radius:40px;background:#ffffff14;border:2px solid #ffffff22;margin-bottom:60px;color:#ffd84d}
.win{width:980px;border-radius:36px;background:#1d1b29;border:2px solid #34304a;box-shadow:0 40px 120px #000a;overflow:hidden}
.bar{display:flex;align-items:center;gap:14px;padding:30px 38px;background:#262338;font-size:44px;font-weight:700}
.dot{width:20px;height:20px;border-radius:50%}
.msgs{padding:44px 40px 50px;display:flex;flex-direction:column;gap:30px;min-height:420px}
.me{align-self:flex-end;max-width:880px;background:#3d63ff;border-radius:36px 36px 8px 36px;padding:38px 44px;font-size:62px;line-height:1.28;font-weight:600}
.ai{align-self:flex-start;max-width:880px;background:#2c2940;border-radius:36px 36px 36px 8px;padding:36px 42px;font-size:52px;line-height:1.32;color:#d8d4ee}
.input{margin:0 40px 40px;padding:26px 34px;border-radius:30px;background:#14121f;color:#cfc9ee;font-size:50px;min-height:110px}
.label{font-size:58px;font-weight:800;color:#ffd84d;margin-bottom:46px;text-align:center;padding:0 60px}
.cur{display:inline-block;width:5px;height:56px;background:#fff;margin-left:4px;vertical-align:-8px}
</style></head><body>%BODY%<script>
const ease=(x)=>1-Math.pow(1-Math.min(1,Math.max(0,x)),3);
const pop=(x)=>{x=Math.min(1,Math.max(0,x));return x<1?0.5+0.5*ease(x)+0.15*Math.sin(x*Math.PI):1};
const $=(id)=>document.getElementById(id);
%JS%
</script></body></html>"""


def _num(n, title, sub=''):
    fs = min(380, int(1500 / max(1, len(str(n)))))   # длинное число («1 396 374») — мельче, чтобы влезло в строку
    body = (f'<div class="num" id="n" style="font-size:{fs}px;white-space:nowrap">{html.escape(n)}</div><div class="title" id="t">{html.escape(title)}</div>'
            + (f'<div class="sub" id="s">{html.escape(sub)}</div>' if sub else ''))
    js = """function render(t,D){
 $('n').style.transform=`scale(${pop(t/0.45)})`; $('n').style.opacity=Math.min(1,t/0.12);
 const a=ease((t-0.2)/0.35); $('t').style.transform=`translateY(${(1-a)*80}px)`; $('t').style.opacity=a;
 if($('s')){const b=ease((t-0.4)/0.35); $('s').style.opacity=b;}}"""
    return body, js


def _title(t, sub='', pill=''):
    body = ((f'<div class="pill" id="p">{html.escape(pill)}</div>' if pill else '') + f'<div class="title" id="t">{html.escape(t)}</div>'
            + (f'<div class="sub" id="s">{html.escape(sub)}</div>' if sub else ''))
    js = """function render(t,D){
 if($('p')){const a=ease(t/0.3); $('p').style.transform=`translateY(${(a-1)*120}px)`; $('p').style.opacity=a;}
 $('t').style.transform=`scale(${pop((t-0.1)/0.45)})`; $('t').style.opacity=Math.min(1,Math.max(0,(t-0.1)/0.12));
 if($('s')){const b=ease((t-0.45)/0.35); $('s').style.opacity=b; $('s').style.transform=`translateY(${(1-b)*40}px)`;}}"""
    return body, js


def _chat(prompt, label='', app='ChatGPT', reply=''):
    body = ((f'<div class="label" id="l">{html.escape(label)}</div>' if label else '') +
            f'<div class="win" id="w"><div class="bar"><span class="dot" style="background:#ff5f57"></span><span class="dot" style="background:#febc2e"></span>'
            f'<span class="dot" style="background:#28c840"></span>&nbsp;{html.escape(app)}</div>'
            f'<div class="msgs"><div class="me" id="me" style="opacity:0"></div><div class="ai" id="ai" style="opacity:0">{html.escape(reply)}</div></div>'
            f'<div class="input" id="in"></div></div>')
    js = f"""const P={json.dumps(prompt, ensure_ascii=False)}, R={json.dumps(bool(reply))};
function render(t,D){{
 if($('l')){{const a=ease(t/0.3); $('l').style.opacity=a;}}
 const w=ease(t/0.35); $('w').style.transform=`translateY(${{(1-w)*260}}px)`; $('w').style.opacity=w;
 const typeEnd=Math.min(D*(R?0.5:0.62), 0.35+P.length/26);
 const n=Math.round(P.length*Math.min(1,Math.max(0,(t-0.35)/(typeEnd-0.35))));
 const sent=t>typeEnd+0.25;
 $('in').innerHTML=sent?'<span style="color:#6f6a8c">Сообщение…</span>':P.slice(0,n).replace(/&/g,'&amp;').replace(/</g,'&lt;')+(Math.floor(t*2.2)%2||n<P.length?'<span class="cur"></span>':'');
 $('me').textContent=P; $('me').style.opacity=sent?ease((t-typeEnd-0.25)/0.2):0;
 $('me').style.transform=`translateY(${{sent?(1-ease((t-typeEnd-0.25)/0.25))*40:40}}px)`;
 if(R){{const a=ease((t-typeEnd-0.9)/0.35); $('ai').style.opacity=a; $('ai').style.transform=`translateY(${{(1-a)*40}}px)`;}}
}}"""
    return body, js


def _list(title, items):
    """items: [[«что», «чем»], ...] — пункты выезжают по очереди, равномерно на всю длину вставки"""
    rows = ''.join(f'<div class="row" id="r{i}"><div class="k">{html.escape(a)}</div><div class="v">{html.escape(b)}</div></div>'
                   for i, (a, b) in enumerate(items))
    body = (f'<div class="title" id="t" style="font-size:96px;margin:0 0 70px">{html.escape(title)}</div>'
            f'<div style="display:flex;flex-direction:column;gap:34px;width:940px">{rows}</div>'
            '<style>.row{display:flex;justify-content:space-between;align-items:center;gap:30px;padding:34px 42px;border-radius:30px;'
            'background:#ffffff10;border:2px solid #ffffff1c}.k{font-size:50px;color:#b9b3d6}.v{font-size:62px;font-weight:800;color:#ffd84d;text-align:right}</style>')
    js = f"""const N={len(items)};
function render(t,D){{
 const a=ease(t/0.3); $('t').style.opacity=a; $('t').style.transform=`translateY(${{(1-a)*-60}}px)`;
 const step=Math.max(0.35,(D*0.8-0.3)/N);
 for(let i=0;i<N;i++){{const b=ease((t-0.3-i*step)/0.3); const e=$('r'+i); e.style.opacity=b; e.style.transform=`translateX(${{(1-b)*-140}}px)`;}}
}}"""
    return body, js


KINDS = {'num': _num, 'title': _title, 'chat': _chat, 'list': _list}
import cards_pro                                 # счётчик, сравнение, точки, №1, карточка ролика, график
KINDS.update(cards_pro.KINDS)


CLEAR = ("body{background:transparent!important}"   # текст прямо на видео: без подложки, тень — чтобы читалось на любом кадре
         ".title,.sub,.label,.k,.v{text-shadow:0 0 3px #000,0 0 3px #000,0 6px 26px #000e}.sub{color:#f1eeff}"
         ".num{filter:drop-shadow(0 0 3px #000) drop-shadow(0 8px 24px #000c)}"
         ".row{background:#0009!important;border-color:#ffffff30!important}.pill{background:#000a}")


# Стили надписей поверх видео — свой в каждом ролике (пользователь: «однотипно во всех видео, надоедает»)
THEMES = {
    'shadow': '',                                # белый текст с тенью (как было)
    'sticker': (".title,.num{background:#ffd84d;color:#14121f!important;-webkit-text-fill-color:#14121f;padding:10px 34px;border-radius:18px;"
                "transform-origin:center;rotate:-2.5deg;text-shadow:none!important;filter:drop-shadow(0 10px 0 #0006)!important}"
                ".sub{background:#fff;color:#14121f!important;padding:10px 26px;border-radius:14px;rotate:1.5deg;text-shadow:none!important}"
                ".pill{background:#ff4fa0!important;color:#fff!important;border:0}.row{background:#fffffff0!important}.k{color:#555!important;text-shadow:none!important}"
                ".v{color:#ff4fa0!important;text-shadow:none!important}"),
    'neon': (".title,.label{color:#fff;text-shadow:0 0 6px #ff4fa0,0 0 18px #ff4fa0,0 0 42px #ff4fa0,0 0 3px #000!important}"
             ".num{background:none!important;color:#5ff2ff!important;-webkit-text-fill-color:#5ff2ff;filter:drop-shadow(0 0 10px #5ff2ff) drop-shadow(0 0 30px #5ff2ff)!important}"
             ".sub{color:#fff!important;font-weight:700;background:#000a;padding:8px 22px;border-radius:12px;border:2px solid #5ff2ff;text-shadow:none!important}.pill{border:3px solid #ff4fa0!important;color:#ff9fd0!important}"
             ".v{color:#5ff2ff!important}"),
    'comic': (".title,.label,.num,.v{font-family:Impact,'Arial Black',sans-serif!important;font-weight:400!important;text-transform:uppercase;"
              "color:#fff!important;-webkit-text-fill-color:#fff;background:none!important;-webkit-text-stroke:6px #000;paint-order:stroke fill;letter-spacing:1px}"
              ".num{color:#ffd84d!important;-webkit-text-fill-color:#ffd84d;-webkit-text-stroke:10px #000}"
              ".sub{font-weight:800;color:#ffd84d!important;-webkit-text-stroke:3px #000;paint-order:stroke fill}"),
    'marker': (".title{display:inline;background:linear-gradient(transparent 38%,#ff4fa0cc 38%,#ff4fa0cc 92%,transparent 92%);padding:0 14px;"
               "box-decoration-break:clone;-webkit-box-decoration-break:clone;line-height:1.35}"
               ".num{background:none!important;color:#fff!important;-webkit-text-fill-color:#fff;font-style:italic}"
               ".sub{background:#000b;padding:8px 22px;border-radius:10px;text-shadow:none!important}"),
    'box': (".title{background:#000c;padding:22px 40px;border-radius:0;border-left:14px solid #5ff2ff;text-align:left;text-shadow:none!important}"
            ".num{background:none!important;color:#5ff2ff!important;-webkit-text-fill-color:#5ff2ff}"
            ".sub{background:#5ff2ff;color:#000!important;padding:8px 24px;text-shadow:none!important;font-weight:700}"),
}
THEME_NAMES = list(THEMES)


def render(cards, out_dir, size=(W, H), clear=False, theme='shadow', panel=False):
    """cards: [(name, kind, kwargs, dur)] → {name: mp4_path}; clear=True — прозрачный фон (.mov с альфой), только текст;
    theme — стиль надписей (THEMES), меняется от ролика к ролику"""
    from playwright.sync_api import sync_playwright
    res = {}
    with sync_playwright() as p:
        b = p.chromium.launch()
        for name, kind, kw, dur in cards:
            pg = b.new_page(viewport={'width': size[0], 'height': size[1]})   # своя страница: const из прошлой карточки не мешают
            body, js = KINDS[kind](**kw)
            html_ = BASE.replace('%BODY%', body).replace('%JS%', js)
            if size != (W, H):                   # карточка в нижнюю часть кадра (формат «реакция»): уменьшаем всё целиком
                z = 0.75
                html_ = html_.replace('</style>', f'body{{zoom:{z};width:{size[0] / z:.0f}px;height:{size[1] / z:.0f}px;padding-top:160px}}</style>', 1)
            if clear:
                html_ = html_.replace('</style>', CLEAR + THEMES.get(theme, '') + '</style>', 1)
            if panel:                            # панель поверх видео: БЕЗ подложки (пользователь: синий фон — никогда), читаемость даёт тень из CLEAR
                html_ = html_.replace('</style>', 'body{background:transparent!important;padding-top:0!important;justify-content:center!important}</style>', 1)
            pg.set_content(html_)
            fdir = os.path.join(out_dir, name + '_f')
            shutil.rmtree(fdir, ignore_errors=True); os.makedirs(fdir)
            for i in range(max(1, int(dur * FPS) + 2)):
                pg.evaluate('([t,D]) => render(t,D)', [i / FPS, dur])
                if clear:
                    pg.screenshot(path=os.path.join(fdir, f'{i:04d}.png'), type='png', omit_background=True)
                else:
                    pg.screenshot(path=os.path.join(fdir, f'{i:04d}.jpg'), type='jpeg', quality=92)
            if clear:
                out = os.path.join(out_dir, name + '.mov')
                subprocess.run(['ffmpeg', '-y', '-v', 'error', '-framerate', str(FPS), '-i', os.path.join(fdir, '%04d.png'),
                                '-c:v', 'png', '-pix_fmt', 'rgba', out], check=True)
            else:
                out = os.path.join(out_dir, name + '.mp4')
                subprocess.run(['ffmpeg', '-y', '-v', 'error', '-framerate', str(FPS), '-i', os.path.join(fdir, '%04d.jpg'),
                                '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '18', '-pix_fmt', 'yuv420p', out], check=True)
            shutil.rmtree(fdir, ignore_errors=True)
            pg.close()
            res[name] = out
        b.close()
    return res
