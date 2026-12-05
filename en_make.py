# Английский Host (US YouTube): берём готовый русский ролик #N (тот же чужой клип, раскладка, образ) →
# Claude адаптирует сценарий на живой американский английский → HeyGen озвучивает тот же аватар по-английски → edit.py собирает out/en<N>.mp4
#   python en_make.py 14
import json, msvcrt, os, re, sys
from pilot_common import HERE, log, claude, json_from
from config import HOST_EN
import write_plan, hg_make, edit

RULES = """You are the writer of "Host", a viral YouTube Shorts blog for an AMERICAN audience. Host is an AI-generated digital avatar presenter,
speaks warm, confident, casual American English, first person. Format: first ~2 seconds of someone else's viral clip (viewer watches it),
then Host breaks it down: why it went viral, what trick in the hook/edit/delivery worked, how to make the same thing (with AI).
Audience: people who want to grow their own channel / become creators.

Below is the RUSSIAN plan of the same video. ADAPT it (do not translate word-for-word): native US phrasing, punchy short sentences,
same facts only (do not invent facts), same structure: hook first line → value breakdown with an open loop in the middle → ending.
Rules:
- "tts": 60–90 English words. Numbers as digits are fine. No Russian, no Telegram, no "link in bio" (there is nothing there yet).
  Ending: a natural call to follow / comment, tied to the topic (e.g. a question for comments, "follow — I break down a viral video every day"). Never mention a pinned comment or a code word (the EN channel has none).
- "inserts": keep the same cards, but translate their args to English; "at" and "until" = ONE plain English word that occurs in "tts"
  (not a name, not a number; "until" appears later than "at"). Drop a card if you can't place it.
- "sounds", "fx": same idea, "at" = a word from the English "tts".
- "keywords": 6–12 lowercase English word stems from tts (for subtitle highlight).
- "hook": up to 28 chars, English. "hook_sub": up to 26 chars (e.g. "watch till the end").
- "cta_badge": {{"text": "up to 22 chars, e.g. FOLLOW FOR MORE", "site": "up to 30 chars, e.g. new breakdown every day"}}.
- "fix": {{}} unless a spoken form must be spelled differently in subtitles.
- "yt_title": up to 70 chars + #shorts, about WHAT HAPPENS in the clip (scene, intrigue, joke, story with a twist). NO question mark. FORBIDDEN: view counts («1.4M views»), «why it went viral/blew up», «breakdown» — every title was this one template and YouTube stopped showing the channel. Vary the structure. "caption": 1-2 lines + 5-8 hashtags (YouTube description).
- "topic": short English topic.
Return ONLY JSON with keys: topic, hook, hook_sub, tts, fix, keywords, inserts, sounds, fx, cta_badge, yt_title, caption.

RUSSIAN PLAN:
{plan}
"""


def adapt(n):
    ru = json.load(open(os.path.join(HERE, 'work', f'n{n}', 'plan.json'), encoding='utf-8'))
    keep = {k: ru[k] for k in ('topic', 'hook', 'hook_sub', 'tts', 'inserts', 'sounds', 'fx', 'keywords', 'cta_badge', 'yt_title') if k in ru}
    work = os.path.join(HERE, 'work', f'en{n}'); os.makedirs(work, exist_ok=True)
    for _ in range(2):
        try:
            tb, ttype = write_plan.title_brief('en', write_plan.recent_titles('en_state.json'), n)   # 14.11: свой тип заголовка, не перевод русского
            keep.pop('yt_title', None)
            en = json_from(claude(RULES.format(plan=json.dumps(keep, ensure_ascii=False, indent=1)) + '\n' + tb, work))
            en = write_plan.fix_title(en, tb, 'en'); en['title_type'] = ttype
            en['tts'] = re.sub(r'\s+', ' ', en['tts']).strip()
            en = write_plan.check(en)            # карточки/звуки только на словах из текста, 50–140 слов
            break
        except ValueError as e:
            log('EN сценарий не прошёл проверку:', e)
    else:
        raise RuntimeError('EN сценарий не вышел')
    en.update(src=ru['src'], src_dur=ru.get('src_dur'), lang='en', ru_id=str(n))
    json.dump(en, open(os.path.join(work, 'plan.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    return en


def make(n):
    pj = os.path.join(HERE, 'work', f'en{n}', 'plan.json')
    en = json.load(open(pj, encoding='utf-8')) if os.path.exists(pj) else adapt(n)   # сценарий уже есть — не переписываем
    log(f'EN #{n}: {en["topic"]} — {len(en["tts"].split())} words')
    ru_ep = json.load(open(os.path.join(HERE, 'plans', f'n{n}.json'), encoding='utf-8'))
    from pilot_common import CFG
    tpl = CFG['templates_en'][n % len(CFG['templates_en'])]   # своя копия шаблона: голос «2» на английском, акцент US
    look = hg_make.LOOKS[(n * 7 + 3) % len(hg_make.LOOKS)]   # каждый ролик — другая локация ИИ-аватара (исходный облик-заготовка в LOOKS не входит)
    raw = os.path.join(HERE, 'in', f'en{n}.mp4')
    if not os.path.exists(raw):
        hg_make.make(tpl['url'], f'{HOST_EN} EN {n} — {en["topic"][:40]}', en['tts'], raw, look)
    react = dict(ru_ep['react'], credit=re.sub(r'^Видео:', 'Video:', ru_ep['react'].get('credit', '')))
    ep = dict(ru_ep, video=os.path.relpath(raw, HERE), out=f'out/en{n}.mp4', lang='en', react=react, script=en['tts'],
              sub_style=list(edit.SUB_STYLES)[(n * 5 + 2) % len(edit.SUB_STYLES)],   # своя подача субтитров, не как у русского ролика
              speed=CFG.get('speed_en', 1.1),   # английский — медленнее русского (1.23): разборчивее для американцев
              hook={'text': en['hook'], 'dur': 3.0, 'sub': en.get('hook_sub', '')}, cta_badge=en.get('cta_badge'), fx=en.get('fx', []),
              fix=en.get('fix', {}), keywords=en.get('keywords', []), inserts=en['inserts'], sounds=en.get('sounds', []),
              exp=dict(ru_ep.get('exp', {}), topic=en['topic'], hook=en['hook'], lang='en'))
    pp = os.path.join(HERE, 'plans', f'en{n}.json')
    json.dump(ep, open(pp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    edit.main(pp)
    os.chdir(HERE)
    log(f'EN #{n} готов → out/en{n}.mp4')
    return os.path.join(HERE, 'out', f'en{n}.mp4')


if __name__ == '__main__':
    lockf = open(os.path.join(HERE, 'pilot.lock'), 'w')   # тот же замок, что у автопилота: HeyGen-браузер один
    msvcrt.locking(lockf.fileno(), msvcrt.LK_NBLCK, 1)
    print(make(int(sys.argv[1])))
