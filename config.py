"""Central configuration loader.

All personal values (channel ids, account handles, browser profiles, API key files, external tool paths)
live in config.json next to this file. config.json is gitignored; copy config.example.json and fill it in.
If config.json is missing, config.example.json is used so the modules still import (useful for reading/tests).
"""
import json, os

HERE = os.path.dirname(os.path.abspath(__file__))


def _load():
    for name in ('config.json', 'config.example.json'):
        p = os.path.join(HERE, name)
        if os.path.exists(p):
            return json.load(open(p, encoding='utf-8')), p
    return {}, os.path.join(HERE, 'config.json')


CFG, CFG_PATH = _load()

HOST = CFG.get('host_name', 'Host')                       # display name of the AI-avatar presenter (persona)
HOST_EN = CFG.get('host_name_en', HOST)
TG_LINK = CFG.get('tg_link', 't.me/your_channel')         # public Telegram channel link used in CTAs
TG_URL = 'https://' + TG_LINK if not TG_LINK.startswith('http') else TG_LINK


def path(key, default=''):
    """Absolute path from the "paths" section of the config (external tools, key files, sibling projects)"""
    return CFG.get('paths', {}).get(key, default)


def ids(key, default=''):
    """Account / channel identifiers from the "accounts" section"""
    return CFG.get('accounts', {}).get(key, default)
