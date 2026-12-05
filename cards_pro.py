# Карточки «как у топовых разборщиков» (разбор рилсов топовых авторов, 31.10): каждая цифра — анимацией, каждая мысль — картинкой.
#   counter — число набегает от нуля + розовая кривая роста + рукописная пометка («за 7 дней»)
#   versus  — два варианта бок о бок: слабый (серый, ✗) против сильного (яркий, ✓), числа набегают
#   dots    — сетка 10×10, загорается N точек + крупный процент («99% идей не берут»)
#   step    — рукописный жёлтый «№1» + заголовок пункта (держит до «№3»)
#   views   — карточка разбираемого ролика (кадр из него) + счётчик просмотров
#   trend   — график ступеньками вниз/вверх с подписями («×1 ×2 ×3»)
# Подключаются в cards.KINDS; рендер общий (cards.render: HTML → кадры → mp4/mov).
import base64, html, json, os

HERE = os.path.dirname(os.path.abspath(__file__))
_CAVEAT = None


def _font():
    """Рукописный Caveat — встраиваем base64 (страница set_content не читает file://)"""
    global _CAVEAT
    if _CAVEAT is None:
        b = base64.b64encode(open(os.path.join(HERE, 'assets', 'fonts', 'Caveat-normal.ttf'), 'rb').read()).decode()
        _CAVEAT = f"<style>@font-face{{font-family:Caveat;src:url(data:font/ttf;base64,{b})}}.hand{{font-family:Caveat,'Segoe Script',cursive;color:#ffe14d;font-weight:700}}</style>"
    return _CAVEAT


e = lambda s: html.escape(str(s))
# «26 млн» / «1 396 374» / «99%» → число набегает, хвост остаётся; JS-функция count(id, текст, доля 0..1)
COUNT_JS = r"""
const count=(id,txt,p)=>{p=p>0?0.12+0.88*p:0.12;const m=String(txt).match(/^([^\d]*)([\d][\d\s.,]*)(.*)$/);if(!m){$(id).textContent=txt;return;}
 const raw=m[2].replace(/\s/g,''),dec=(raw.split(/[.,]/)[1]||'').length,val=parseFloat(raw.replace(',','.'));
 let v=val*Math.min(1,Math.max(0,p));let s=dec?v.toFixed(dec).replace('.',m[2].includes(',')?',':'.'):Math.round(v).toString();
 if(!dec&&/\d\s\d/.test(m[2]))s=s.replace(/\B(?=(\d{3})+(?!\d))/g,' ');$(id).textContent=m[1]+s+(m[2].match(/\s*$/)[0])+m[3];};
"""


def counter(n, title='', note='', curve='up'):
    up = curve != 'down'
    body = (_font() + f'<div class="title" id="t" style="font-size:84px;margin:0 0 20px">{e(title)}</div>'
            f'<div class="num" id="n" style="font-size:{min(260, int(1300 / max(1, len(str(n)))))}px;white-space:nowrap">{e(n)}</div>'
            f'<div style="position:relative;width:900px;height:420px;margin-top:10px">'
            f'<svg width="900" height="420" style="position:absolute;left:0;top:0"><defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1">'
            f'<stop offset="0" stop-color="{'#ff4fa0' if up else '#ff4f4f'}" stop-opacity=".55"/><stop offset="1" stop-color="{'#ff4fa0' if up else '#ff4f4f'}" stop-opacity="0"/></linearGradient></defs>'
            f'<path id="area" fill="url(#g)"/><path id="ln" fill="none" stroke="{'#ff4fa0' if up else '#ff4f4f'}" stroke-width="10" stroke-linecap="round"/>'
            f'<circle id="dt" r="16" fill="#fff"/></svg>'
            f'<div class="hand" id="nt" style="position:absolute;left:30px;top:20px;font-size:110px;transform:rotate(-6deg)">{e(note)}</div></div>')
    js = COUNT_JS + f"""const N={json.dumps(str(n))},UP={json.dumps(up)};
function render(t,D){{const a=ease(t/0.35);$('t').style.opacity=a;$('t').style.transform=`translateY(${{(1-a)*-50}}px)`;
 const p=ease((t-0.15)/Math.max(0.8,D*0.6));count('n',N,p);$('n').style.transform=`scale(${{pop(t/0.4)}})`;
 const pts=[];for(let i=0;i<=60;i++){{const x=i/60;if(x>p)break;const y=UP?Math.pow(x,2.2):1-Math.pow(x,0.5);pts.push([20+x*860,400-y*370]);}}
 if(pts.length>1){{const d='M'+pts.map(q=>q.join(',')).join(' L');$('ln').setAttribute('d',d);
  $('area').setAttribute('d',d+` L${{pts[pts.length-1][0]}},420 L20,420 Z`);const l=pts[pts.length-1];$('dt').setAttribute('cx',l[0]);$('dt').setAttribute('cy',l[1]);}}
 const b=ease((t-0.6)/0.4);$('nt').style.opacity=b;$('nt').style.clipPath=`inset(0 ${{(1-b)*100}}% 0 0)`;}}"""
    return body, js


def versus(a_title, a_n, b_title, b_n, title=''):
    card = lambda k, t, n, cls: (f'<div class="vs {cls}" id="c{k}"><div class="vt">{e(t)}</div><div class="vn" id="n{k}">{e(n)}</div>'
                                 f'<div class="mark" id="m{k}">{"✗" if k == 0 else "✓"}</div></div>')
    body = ((f'<div class="title" id="t" style="font-size:84px;margin:0 0 50px">{e(title)}</div>' if title else '') +
            '<div style="display:flex;gap:40px;align-items:stretch">' + card(0, a_title, a_n, 'weak') + card(1, b_title, b_n, 'strong') + '</div>'
            '<style>.vs{width:440px;border-radius:34px;padding:44px 34px;display:flex;flex-direction:column;gap:30px;position:relative;background:#ffffff12;border:3px solid #ffffff22}'
            '.vt{font-size:54px;font-weight:700;line-height:1.15;min-height:190px}.vn{font-size:96px;font-weight:900;white-space:nowrap}'
            '.weak .vn{color:#9a95b5}.strong{border-color:#ff4fa0;background:#ff4fa01f;box-shadow:0 0 60px #ff4fa055}.strong .vn{color:#ffe14d}'
            '.mark{position:absolute;top:-34px;right:-20px;width:96px;height:96px;border-radius:50%;font-size:64px;font-weight:900;display:flex;align-items:center;justify-content:center;opacity:0}'
            '.weak .mark{background:#ff4040}.strong .mark{background:#2ecc71}</style>')
    js = COUNT_JS + f"""const A={json.dumps(str(a_n))},B={json.dumps(str(b_n))};
function render(t,D){{if($('t')){{const a=ease(t/0.3);$('t').style.opacity=a;}}
 const a=ease(t/0.35),b=ease((t-0.35)/0.35);$('c0').style.opacity=a;$('c0').style.transform=`translateX(${{(1-a)*-200}}px)`;
 $('c1').style.opacity=b;$('c1').style.transform=`translateX(${{(1-b)*200}}px)`;
 count('n0',A,ease((t-0.2)/0.6));count('n1',B,ease((t-0.5)/Math.max(0.8,D*0.45)));
 const m=Math.min(D*0.6,1.6);$('m0').style.opacity=t>m?1:0;$('m0').style.transform=`scale(${{pop((t-m)/0.3)}})`;
 $('m1').style.opacity=t>m+0.2?1:0;$('m1').style.transform=`scale(${{pop((t-m-0.2)/0.3)}})`;$('c0').style.filter=t>m?'grayscale(1) brightness(.7)':'';}}"""
    return body, js


def dots(n, big, title=''):
    n = max(0, min(100, int(n)))
    cells = ''.join(f'<i id="d{i}"></i>' for i in range(100))
    body = ((f'<div class="title" id="t" style="font-size:84px;margin:0 0 50px">{e(title)}</div>' if title else '') +
            f'<div style="display:grid;grid-template-columns:repeat(10,58px);gap:24px">{cells}</div>'
            f'<div class="num" id="b" style="font-size:200px;margin-top:40px">{e(big)}</div>'
            '<style>i{width:58px;height:58px;border-radius:50%;background:#ffffff30;display:block}</style>')
    js = COUNT_JS + f"""const N={n},BIG={json.dumps(str(big))};
function render(t,D){{if($('t')){{$('t').style.opacity=ease(t/0.3);}}
 for(let i=0;i<100;i++){{const r=Math.floor(i/10),c=i%10,s=ease((t-0.05-(r+c)*0.025)/0.2);const d=$('d'+i);d.style.transform=`scale(${{s}})`;
d.style.background='#ffffff30';}}
 const lit=ease((t-0.8)/0.5);const pick={json.dumps([(i * 37 + 11) % 100 for i in range(n)])};
 for(const k of pick){{const d=$('d'+k);d.style.background=lit>0?`rgba(255,225,77,${{lit}})`:'#ffffff30';d.style.boxShadow=lit>0?`0 0 ${{30*lit}}px #ffe14d`:'none';}}
 count('b',BIG,ease((t-0.6)/0.7));$('b').style.opacity=ease((t-0.6)/0.3);}}"""
    return body, js


def step(n, title, sub=''):
    body = (_font() + f'<div class="hand" id="h" style="font-size:300px;line-height:1;transform:rotate(-5deg)">№{e(n)}</div>'
            f'<div class="title" id="t" style="margin-top:30px">{e(title)}</div>' + (f'<div class="sub" id="s">{e(sub)}</div>' if sub else ''))
    js = """function render(t,D){const a=ease(t/0.45);$('h').style.clipPath=`inset(0 ${(1-a)*100}% 0 0)`;
 const b=ease((t-0.3)/0.35);$('t').style.opacity=b;$('t').style.transform=`scale(${pop((t-0.3)/0.45)})`;
 if($('s')){$('s').style.opacity=ease((t-0.6)/0.3);}}"""
    return body, js


def views(n, title='', img='', label='просмотров'):
    pic = f'<img id="im" src="data:image/jpeg;base64,{img}" style="width:520px;height:700px;object-fit:cover;border-radius:34px;box-shadow:0 30px 90px #000c">' if img else ''
    body = ((f'<div class="title" id="t" style="font-size:80px;margin:0 0 40px">{e(title)}</div>' if title else '') + pic +
            f'<div style="display:flex;align-items:baseline;gap:22px;margin-top:36px"><div class="num" id="n" style="font-size:150px;white-space:nowrap">{e(n)}</div>'
            f'<div class="sub" id="l" style="margin:0;padding:0">{e(label)}</div></div>')
    js = COUNT_JS + f"""const N={json.dumps(str(n))};
function render(t,D){{if($('t'))$('t').style.opacity=ease(t/0.3);
 if($('im')){{const a=ease(t/0.4);$('im').style.transform=`translateY(${{(1-a)*160}}px) rotate(${{(1-a)*-6}}deg)`;$('im').style.opacity=a;}}
 count('n',N,ease((t-0.25)/Math.max(0.8,D*0.55)));$('l').style.opacity=ease((t-0.3)/0.3);}}"""
    return body, js


def trend(labels, title='', dir='down'):
    labels = [str(x) for x in labels][:4] or ['×1', '×2', '×3']
    k = len(labels)
    body = ((f'<div class="title" id="t" style="font-size:84px;margin:0 0 40px">{e(title)}</div>' if title else '') +
            '<div style="position:relative;width:900px;height:640px"><svg width="900" height="640" style="position:absolute">'
            '<path id="ln" fill="none" stroke-width="12" stroke-linejoin="round" stroke-linecap="round"/><circle id="dt" r="18" fill="#fff"/></svg>'
            + ''.join(f'<div class="lb" id="l{i}" style="left:{90 + i * 780 // k}px">{e(x)}</div>' for i, x in enumerate(labels)) +
            '</div><style>.lb{position:absolute;top:0;font-size:64px;font-weight:800;opacity:0}</style>')
    js = f"""const K={k},DOWN={json.dumps(dir != 'up')};
function render(t,D){{if($('t'))$('t').style.opacity=ease(t/0.3);
 const col=DOWN?'#ff4f4f':'#2ecc71';$('ln').setAttribute('stroke',col);
 const p=ease((t-0.2)/Math.max(0.9,D*0.65));const pts=[[20,DOWN?110:600]];
 for(let i=0;i<K;i++){{const x=90+i*780/K,lvl=(i+1)/(K+0.3);const y=DOWN?110+lvl*480:600-lvl*480;pts.push([x,pts[pts.length-1][1]],[x,y]);}}
 pts.push([880,pts[pts.length-1][1]]);
 const segs=pts.length-1,u=p*segs,full=Math.floor(u),fr=u-full;const sh=pts.slice(0,full+1);
 if(full<segs){{const a=pts[full],b=pts[full+1];sh.push([a[0]+(b[0]-a[0])*fr,a[1]+(b[1]-a[1])*fr]);}}
 $('ln').setAttribute('d','M'+sh.map(q=>q.join(',')).join(' L'));const l=sh[sh.length-1];$('dt').setAttribute('cx',l[0]);$('dt').setAttribute('cy',l[1]);
 for(let i=0;i<K;i++){{const on=u>=1+i*2;const e=$('l'+i);const sy=pts[2+i*2][1];e.style.top=(sy+(DOWN?-95:20))+'px';e.style.opacity=on?1:0;e.style.color=col;e.style.transform=`scale(${{on?pop((u-1-i*2)/0.6):0}})`;}}}}"""
    return body, js


ICONS = {'youtube': ('#ff0033', '▶'), 'tiktok': ('#111', '♪'), 'instagram': ('linear-gradient(45deg,#feda75,#d62976,#4f5bd5)', '◎'), 'telegram': ('#2aabee', '➤'), 'vk': ('#0077ff', 'VK')}


def convert(n, result, platform='youtube', label='просмотров', result_label='доход', good=True):
    """Иконка площадки + число просмотров → ▼ → итог (зелёный — заработок, красный — ноль/потеря). Как «33 000 000 → ≈ $0»"""
    bg, ch = ICONS.get(platform, ICONS['youtube'])
    col = '#2ee66b' if good else '#ff4f4f'
    body = (f'<div style="display:flex;align-items:center;gap:30px"><div style="width:120px;height:120px;border-radius:30px;background:{bg};display:flex;'
            f'align-items:center;justify-content:center;font-size:66px;font-weight:900;color:#fff">{ch}</div>'
            f'<div><div class="num" id="n" style="font-size:120px;background:none;color:#fff;-webkit-text-fill-color:#fff;white-space:nowrap">{e(n)}</div>'
            f'<div class="sub" style="margin:0;padding:0;text-align:left">{e(label)}</div></div></div>'
            f'<div id="ar" style="font-size:90px;color:#9a95b5;margin:30px 0 10px">▼</div>'
            f'<div class="num" id="r" style="font-size:190px;background:none;color:{col};-webkit-text-fill-color:{col};white-space:nowrap;filter:drop-shadow(0 0 30px {col}66)">{e(result)}</div>'
            f'<div class="sub" id="rl" style="margin-top:6px">{e(result_label)}</div>')
    js = COUNT_JS + f"""const N={json.dumps(str(n))},R={json.dumps(str(result))};
function render(t,D){{count('n',N,ease(t/Math.max(0.6,D*0.35)));const m=Math.min(D*0.4,1.1);
 const a=ease((t-m)/0.25);$('ar').style.opacity=a;$('ar').style.transform=`translateY(${{(1-a)*-30}}px)`;
 const b=t>m+0.2;$('r').style.opacity=b?1:0;$('rl').style.opacity=b?1:0;count('r',R,ease((t-m-0.2)/0.6));$('r').style.transform=`scale(${{pop((t-m-0.2)/0.4)}})`;}}"""
    return body, js


KINDS = {'convert': convert, 'counter': counter, 'versus': versus, 'dots': dots, 'step': step, 'views': views, 'trend': trend}
