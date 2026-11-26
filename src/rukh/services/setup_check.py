"""Plain checks of the AI set-up on the computer that runs Rukh: is the .env file where Rukh reads it, are the keys in
it, and is a key sitting somewhere it should not be. Used by the Rukh window at start and by Check AI.bat."""

from __future__ import annotations

import os
import re
from pathlib import Path

from rukh.config import get_settings

KEY_NAMES = ('RUKH_GROQ_API_KEY', 'RUKH_GEMINI_API_KEY')
_KEY_LINE = re.compile(r'^[ \t]*(RUKH_[A-Z_]*(?:API_KEY|PASSWORD))[ \t]*=[ \t]*([^\s#]\S*)', re.MULTILINE)


def env_findings(folder: Path | None = None) -> list[str]:
    """Problems with the .env set-up in the folder Rukh starts from, as sentences that say how to fix them."""
    root = (folder or Path.cwd()).resolve()
    found: list[str] = []
    env = root / '.env'
    for wrong in ('.env.txt', '.env.env', 'env', 'env.txt', '.env.example.txt'):
        if (root / wrong).is_file() and not env.is_file():
            found.append(f'Found "{wrong}" but no ".env". Rename "{wrong}" to exactly ".env" (Windows may hide the '
                         '".txt" ending; rename it in VS Code to be sure).')
    s = get_settings()
    hosted = bool(os.environ.get('RENDER')) or bool(s.groq_api_key or s.gemini_api_key)
    if not env.is_file() and not found and not hosted:
        # On a hosting service the keys come from its dashboard, so a missing .env is normal there.
        found.append(f'No ".env" file in {root}. Copy ".env.example", name the copy ".env", and put your keys in it.')
    example = root / '.env.example'
    if example.is_file():
        try:
            leaked = [m.group(1) for m in _KEY_LINE.finditer(example.read_text(encoding='utf-8', errors='replace'))]
        except OSError:
            leaked = []
        if leaked:
            found.append(f'A key or password is written in ".env.example" ({", ".join(sorted(set(leaked)))}). Delete '
                         'it from there and keep it only in ".env": ".env.example" is shared with the code, for '
                         'example on GitHub. If you already shared it, make a new key or choose a new password.')
    if env.is_file():
        try:
            names = re.findall(r'^[ \t]*([A-Z_]+)[ \t]*=', env.read_text(encoding='utf-8', errors='replace'),
                               re.MULTILINE)
        except OSError:
            names = []
        for name in sorted(set(names)):
            if name in ('GEMINI_API_KEY', 'GOOGLE_API_KEY', 'GROQ_API_KEY'):
                right = 'RUKH_GROQ_API_KEY' if 'GROQ' in name else 'RUKH_GEMINI_API_KEY'
                found.append(f'".env" has {name}. Rukh only reads names that start with RUKH_: rename it to {right}.')
    for name, value in (('RUKH_GEMINI_API_KEY', s.gemini_api_key), ('RUKH_GROQ_API_KEY', s.groq_api_key)):
        if value and (len(value) < 20 or re.search(r'[\s"\'<>]', value) or 'your' in value.lower()):
            found.append(f'{name} does not look like a real key. Copy it again from the provider, paste it straight '
                         'after the "=" with no quotes or spaces, and save.')
    return found


def ai_status() -> list[str]:
    """Which AI services Rukh will use, without contacting any of them."""
    from rukh.services import voice

    s = get_settings()
    cloud = []
    if s.groq_api_key:
        cloud.append(f'Groq ({s.groq_model})')
    if s.gemini_api_key:
        cloud.append(f'Google Gemini ({s.gemini_model})')
    lines = []
    if cloud:
        lines.append(f'AI for Ask Rukh: {" and ".join(cloud)}, in the order set in the Admin Console.')
    else:
        lines.append('AI for Ask Rukh: no key found, so Ask Rukh gives its built-in answers (in English).')
    speech = voice.services()
    if speech:
        lines.append(f'Talk to Rukh voice: {voice.SERVICE_NAMES[speech[0]]}.')
    else:
        lines.append('Talk to Rukh voice: off until RUKH_GEMINI_API_KEY or RUKH_GROQ_API_KEY is set in .env.')
    return lines
