"""Interview Room: practice interviews with Rukh Recruiter, follow-up questions and a report card.

Questions come from an AI provider when one is available, and every question passes a fairness guard first, or
from Rukh's own question banks. After each main answer the recruiter may ask one follow-up question. Answers are
scored by Rukh's rules on five criteria from 1 to 5: technical accuracy, structure, relevance, evidence and clarity.
The scores show how an answer is built; they cannot check whether it is true.
"""

from __future__ import annotations

import json
import math
import random
import re
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta, timezone
from functools import cache
from typing import Any

from rapidfuzz import fuzz, process
from sqlmodel import col, select

from rukh.db.engine import session_scope
from rukh.db.models import InterviewAnswer, InterviewSession, User, utcnow
from rukh.db.seed import load_starter
from rukh.domain.text import normalise
from rukh.services import admin, documents, profiles, providers
from rukh.services.auth import get_user
from rukh.services.catalog import get_catalog
from rukh.services.redact import known_names, redact

CRITERIA = ('technical', 'structure', 'relevance', 'evidence', 'clarity')
LABELS = {'technical': 'Technical accuracy', 'structure': 'Structure', 'relevance': 'Relevance',
          'evidence': 'Evidence', 'clarity': 'Clarity'}
KINDS = {'hr': 'HR and behavioural', 'technical': 'Technical'}
KIND_PHRASES = {'hr': 'HR and behavioural', 'technical': 'technical'}
LEVELS = {'entry': 'Entry level', 'experienced': 'Experienced'}
COUNTS = {5: 12, 8: 20, 10: 25}
"""Questions per interview and the minutes it usually takes."""
COMPUTING_FIELDS = ('Artificial intelligence', 'Data and analytics', 'Databases', 'Software', 'Security',
                    'IT infrastructure', 'Business and IT', 'Statistics')
"""Career fields whose essential skills all have technical questions in skill_questions.json."""
IMPORTANT_WEIGHT = 0.5
MIN_WORDS = 15
FOLLOW_MIN_WORDS = 5
MAX_ANSWER = 4000
MAX_ROLE = 80
PKT = timezone(timedelta(hours=5), 'PKT')
NUMBER_WORDS = {'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten', 'twenty', 'hundred',
                'thousand', 'half', 'double', 'twice', 'percent'}
STAR = {
    'situation': r'\b(when|during|while|in my|at my|last (year|semester|summer)|in (a|our|the) (project|team|class))\b',
    'task': r'\b(had to|needed to|was asked|my (job|task|role|goal)|goal was|asked me)\b',
    'action': r'\bi (\w+ed|built|wrote|made|took|set|led|found|ran|chose|spoke|met|told|gave|did|kept|began|drew|'
              r'brought|taught|sent|put|went|compared|removed|added|asked|split|cut|got|paired|showed|would)\b',
    'result': r'\b(as a result|result|so that|which (meant|led|saved|reduced|helped)|reduced|increased|improved|'
              r'saved|finished|delivered|now|learned|outcome)\b',
}
STEPS = r'\b(first|then|next|after that|finally|because|so|if|also|which|instead)\b'
EXAMPLES = r'\b(for example|for instance|such as|e\.g|in my|in our|last (year|semester|summer)|once|when i)\b'
STOP_WORDS = {'about', 'after', 'again', 'answer', 'before', 'being', 'could', 'describe', 'example', 'explain',
              'there', 'their', 'these', 'thing', 'think', 'those', 'through', 'what', 'when', 'where', 'which',
              'while', 'would', 'should', 'something', 'someone', 'other', 'others', 'your', 'yours', 'tell', 'time',
              'walk', 'give', 'have', 'with', 'from', 'that', 'this', 'into', 'does', 'make', 'want', 'like'}

# Fairness guard

PROTECTED = re.compile('|'.join((
    # Religion and sect
    r'\breligio', r'\bfaith\b', r'\bpray', r'\bnamaz\b', r'\bsalah\b', r'\bfasting\b', r'\bfast during\b',
    r'\bramadan\b', r'\bramzan\b', r'\bmosque', r'\bmasjid', r'\bchurch', r'\btemple\b', r'\bgurdwara', r'\bsects?\b',
    r'\bsectarian', r'\bshia\b', r'\bshi\'?ite', r'\bsunni', r'\bahmadi', r'\bqadiani', r'\bdeobandi', r'\bbarelvi',
    r'\bwahh?abi', r'\bismaili', r'\bbohra', r'\bmuslim', r'\bislam', r'\bhindu', r'\bchristian', r'\bsikh',
    r'\bparsi', r'\bjewish', r'\bjews?\b', r'\bgod\b', r'\ballah\b', r'\batheis', r'\bhijab', r'\bbeard', r'\bburqa',
    r'\bniqab', r'\bpurdah', r'\bdupatta', r'\beid\b', r'\bqur\'?an\b', r'\bhajj?\b', r'\bumrah\b', r'\bmazhab',
    r'\bmaslak', r'\bfirqa', r'\bdeen\b', r'\bimam\b', r'\bmadrassa', r'\bmadrasa', r'\bchurch',
    r'\bwhich (sect|faith|religion|community|clan|family) (are|do) you\b',
    # Caste, ethnicity and origin
    r'\bcastes?\b', r'\bbiradari', r'\bzaat\b', r'\bqaum\b', r'\btribe', r'\btribal\b', r'\bethnic',
    r'\brace\b(?!\s+conditions?)',
    r'\bracial', r'\bskin colou?r', r'\bnationality', r'\bcitizenship', r'\bdomicile', r'\bmother tongue',
    r'\bwhere are you (originally )?from\b', r'\bpashtun', r'\bpathan', r'\bbaloch', r'\bsindhi', r'\bpunjabi',
    r'\bmuhajir', r'\bmohajir', r'\bsaraiki', r'\bhazara\b', r'\bsyed\b', r'\bclan\b', r'\bbaradari',
    r'\bwhich community (are|do) you\b',
    r'\b(your|which) (province|hometown|home town|native (place|town|village|language))\b',
    r'\bwhere were you born', r'\bwere you born\b', r'\b(are you )?(a )?male or (a )?female\b',
    # Marital status, marriage and family plans
    r'\bmarital', r'\bmarri(ed|age|y)\b', r'\bwedding', r'\bspouse', r'\bhusband', r'\bwife\b', r'\bwives\b',
    r'\bfianc', r'\bengaged to\b', r'\bdivorc', r'\bwidow', r'\bboyfriend', r'\bgirlfriend', r'\bare you single\b',
    r'\brelationship status', r'\bpregnan', r'\bmaternity', r'\bpaternity', r'\bfamily plan', r'\bstart(ing)? a family',
    r'\bhave (a )?family\b', r'\bchildcare', r'\bday ?care\b', r'\bbab(y|ies)\b', r'\bkids\b',
    r'\b(your|any|have|having|want|plan\w*|more|young|how many|own) (children|child)\b',
    r'\b(your|their|his|her) (family|father|mother|parents|husband|wife|in-laws)\b', r'\bfather', r'\bmother\b',
    r'\bin-laws\b', r'\bfamily (background|status|life|situation|responsibilit|commitment|business|pressure)',
    r'\blive with\b', r'\bliving with\b', r'\bare you engaged\b', r'\bin a relationship\b', r'\bnikah\b',
    r'\bshaa?di', r'\brishta', r'\bsettle down\b', r'\bdependa?nts?\b', r'\b(big|large|small) family\b',
    r'\b(have a|your) partner\b(?! (company|companies|organi[sz]ation|firm|university|school|bank|agency))',
    # Age
    r'\bhow old\b', r'\b(your|their|his|her|candidate\'?s?) age\b', r'\bage (are|is|do|did)\b', r'\bdate of birth',
    r'\byear of birth', r'\bwhen were you born', r'\bborn in\b', r'\bretire', r'\btoo (old|young)\b',
    # Health and disability
    r'\bdisab', r'\bhandicap', r'\billness', r'\bmedical', r'\bmedication', r'\bmental health', r'\bsick\b',
    r'\b(your|their|his|her|personal) health\b', r'\bhealth (condition|issue|problem|history|record|status)',
    r'\bchronic\b', r'\bblood (group|type)', r'\b(your|their|his|her) (weight|height)\b', r'\btherapy',
    r'\bdepress', r'\banxiety\b',
    # Pay history and money at home
    r'\bsalary history', r'\b(current|previous|last|past|present) (salary|pay|package|ctc|compensation|income)',
    r'\bhow much (do|did) you (earn|make)', r'\bwhat (do|did) you earn', r'\bpay history', r'\bfamily income',
    r'\bhousehold income', r'\bparents\'? (income|jobs?|occupation)',
    # Politics, gender and sexuality
    r'\bpolitic', r'\bvoted?\b', r'\bwho did you vote', r'\bgender\b', r'\bsexual', r'\bsexuality',
)), re.IGNORECASE)


def is_fair(text: str) -> bool:
    """False when a question touches a protected topic: religion or sect, caste or ethnicity, marital status,
    marriage, children or family plans, age, health or disability, pay history, politics, gender or sexuality."""
    return not PROTECTED.search(' '.join((text or '').split()))


# Questions


@dataclass(frozen=True, slots=True)
class Question:
    key: str
    kind: str
    """Behavioural, Motivation or Technical."""
    short: str
    text: str
    keywords: tuple[str, ...]
    example: str
    """An example answer or an outline of a good one."""
    skill: str = ''
    number: int = 0
    """1 to N for main questions, 0 for follow-ups."""
    parent: int | None = None
    """For a follow-up, the position of its main question."""
    source: str = 'bank'
    """bank, ai or rules."""

    @property
    def follow_up(self) -> bool:
        return self.parent is not None

    def to_dict(self) -> dict[str, Any]:
        return {'key': self.key, 'kind': self.kind, 'short': self.short, 'text': self.text,
                'keywords': list(self.keywords), 'example': self.example, 'skill': self.skill,
                'number': self.number, 'parent': self.parent, 'source': self.source}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Question:
        parent = data.get('parent')
        return cls(str(data.get('key', '')), str(data.get('kind', 'Behavioural')), str(data.get('short', '')),
                   str(data.get('text', '')), tuple(str(k) for k in data.get('keywords', [])),
                   str(data.get('example', '')), str(data.get('skill', '')), int(data.get('number') or 0),
                   int(parent) if parent is not None else None, str(data.get('source', 'bank')))


@dataclass(frozen=True, slots=True)
class Feedback:
    scores: dict[str, int]
    overall: float
    tips: list[str]
    words: int


@cache
def _bank() -> dict[str, Any]:
    return load_starter('interview_questions.json')


@cache
def _skill_bank() -> dict[str, Any]:
    return load_starter('skill_questions.json')


def role_phrase(role: str) -> str:
    """How a role reads inside a sentence: 'data analyst', but 'AI engineer'."""
    words = []
    for word in role.split():
        words.append(word.lower() if word[:1].isupper() and word[1:] == word[1:].lower() and len(word) > 1 else word)
    return ' '.join(words)


def _article(phrase: str) -> str:
    return 'an' if phrase[:1].lower() in 'aeiou' or phrase.split(' ', 1)[0] in {'AI', 'ML', 'NLP', 'SEO', 'IT', 'R'} \
        else 'a'


def _general(item: dict[str, Any], role: str = '') -> Question:
    text = item['text']
    if item['key'] == 'why-career':
        phrase = role_phrase(role) if role else ''
        text = f'Why do you want to work as {_article(phrase)} {phrase}?' if phrase else text
    elif role:
        text = text.replace('{role}', role_phrase(role))
    else:
        text = text.replace('as a {role}', 'in this role').replace('{role}', 'this')
    return Question(item['key'], item['kind'], item.get('short', text), text, tuple(item.get('keywords', [])),
                    item.get('example', ''))


def _skill_question(item: dict[str, Any], skill_label: str = '', role: str = '') -> Question:
    text = item['text'].replace('{role}', role_phrase(role) if role else 'this')
    return Question(item['key'], 'Technical', text, text, tuple(item.get('keywords', [])), item.get('outline', ''),
                    skill_label)


def skill_questions(skill_key: str) -> list[Question]:
    label = get_catalog().skill_label(skill_key)
    return [_skill_question(q, label) for q in _skill_bank()['skills'].get(skill_key, [])]


def general_questions() -> list[Question]:
    """The behavioural and motivation questions, at every level."""
    return [_general(item) for item in _bank()['general']]


def all_bank_questions() -> Iterator[Question]:
    """Every question Rukh can ask from its own banks, for checks and the admin panel."""
    yield from general_questions()
    for items in _bank()['careers'].values():
        yield from (_general(item) for item in items)
    for key in _skill_bank()['skills']:
        yield from skill_questions(key)
    yield from (_skill_question(item, role='Data Analyst') for item in _skill_bank()['general'])


ROLE_ALIASES = {'ml': 'machine learning', 'ai/ml': 'ai', 'swe': 'software developer', 'sde': 'software developer',
                'software engineer': 'software developer', 'programmer': 'software developer',
                'qa': 'software qa engineer', 'sqa': 'software qa engineer', 'tester': 'software qa engineer',
                'devops': 'devops engineer', 'sre': 'site reliability engineer', 'ux': 'ui ux designer',
                'bi': 'bi developer', 'cv': 'computer vision', 'gen ai': 'ai', 'genai': 'ai',
                'data science': 'data scientist', 'cyber security': 'cyber security analyst',
                'frontend engineer': 'frontend developer', 'backend engineer': 'backend developer',
                'full stack engineer': 'full stack developer', 'android developer': 'mobile app developer',
                'ios developer': 'mobile app developer', 'flutter developer': 'mobile app developer'}
GENERIC_ROLES = {'engineer', 'developer', 'analyst', 'manager', 'officer', 'specialist', 'consultant', 'designer',
                 'assistant', 'executive', 'trainee', 'associate', 'intern', 'scientist', 'administrator'}
SENIORITY = re.compile(r'\b(junior|senior|jr|sr|trainee|intern|internship|graduate|fresh|entry|level|associate|lead|'
                       r'principal|role|position|job)\b')


def match_career(role: str) -> str | None:
    """The catalogue career whose title best matches the role text, or None when nothing is close."""
    catalog = get_catalog()
    query = SENIORITY.sub(' ', normalise(role))
    query = ' '.join(query.split())
    if not query:
        return None
    for alias, full in sorted(ROLE_ALIASES.items(), key=lambda kv: -len(kv[0])):
        query = re.sub(rf'(?<![\w/]){re.escape(alias)}(?![\w/])', full, query)
    if query in GENERIC_ROLES:
        return None
    titles = {key: normalise(occ.title) for key, occ in catalog.occupations.items()}
    for key, title in titles.items():
        if title == query:
            return key
    found = process.extractOne(query, titles, scorer=fuzz.token_sort_ratio, score_cutoff=78)
    if found is None:
        found = process.extractOne(query, titles, scorer=fuzz.token_set_ratio, score_cutoff=90)
    return str(found[2]) if found else None


def default_role(user: User | None) -> str:
    """The person's target career title, used to prefill the role."""
    key = profiles.target_key(user) if user else None
    occupation = get_catalog().occupations.get(key) if key else None
    return occupation.title if occupation else ''


def _career_for(role: str, user: User | None) -> str:
    """The career whose skills the technical questions cover. A typed role that matches no career gets general
    questions rather than the target career's, so a Chef is not asked about SQL."""
    key = match_career(role)
    if key is None and user is not None and not role.strip():
        key = profiles.target_key(user)
    return key or ''


def career_skills(occupation_key: str) -> list[tuple[str, str]]:
    """Essential then important skills of a career, as (key, label), strongest first."""
    occupation = get_catalog().occupations.get(occupation_key)
    if occupation is None:
        return []
    essential = sorted((s for s in occupation.skills if s.essential), key=lambda s: -s.weight)
    important = sorted((s for s in occupation.skills if not s.essential and s.weight >= IMPORTANT_WEIGHT),
                       key=lambda s: -s.weight)
    return [(s.key, s.label) for s in [*essential, *important]]


def _recent_keys(user_id: int, sessions: int = 2) -> set[str]:
    with session_scope() as session:
        rows = session.exec(select(InterviewSession.questions).where(InterviewSession.user_id == user_id)
                            .order_by(col(InterviewSession.created_at).desc()).limit(sessions)).all()
    return {str(q.get('key', '')) for questions in rows for q in questions}


def _session_count(user_id: int) -> int:
    with session_scope() as session:
        return len(session.exec(select(InterviewSession.id).where(InterviewSession.user_id == user_id)).all())


def bank_questions(role: str, kind: str, count: int, level: str, occupation_key: str, *, seed: int = 0,
                   avoid: Iterable[str] = ()) -> list[Question]:
    """Questions from Rukh's banks. HR interviews open with your background and close with why this role;
    technical interviews open with a project and then cover the career's essential and important skills."""
    rng = random.Random(seed)
    avoided = set(avoid)
    experienced = level == 'experienced'
    general = {item['key']: item for item in _bank()['general']}
    if kind == 'hr':
        pool = [item for key, item in general.items() if key not in ('walk-through', 'why-career')
                and (experienced or item.get('level') != 'experienced')]
        rng.shuffle(pool)
        pool.sort(key=lambda item: (item['key'] in avoided, not (experienced and item.get('level') == 'experienced')))
        middle = [_general(item, role) for item in pool[:max(0, count - 2)]]
        return [_general(general['walk-through'], role), *middle, _general(general['why-career'], role)][:count]

    chosen: list[Question] = [_general(general['proud-project'], role)]
    own = [_general(item, role) for item in _bank()['careers'].get(occupation_key, [])]
    rng.shuffle(own)
    own.sort(key=lambda q: q.key in avoided)
    chosen += own[:max(0, min(2, count - 2))]
    lists: list[list[Question]] = []
    for skill_key, _ in career_skills(occupation_key):
        items = skill_questions(skill_key)
        if experienced:
            items.reverse()
        items.sort(key=lambda q: q.key in avoided)
        if items:
            lists.append(items)
    if lists:
        offset = seed % len(lists)
        lists = lists[offset:] + lists[:offset]
    used = {normalise(q.text) for q in chosen}
    while len(chosen) < count and any(lists):
        for items in lists:
            while items and len(chosen) < count:
                question = items.pop(0)
                if normalise(question.text) not in used:
                    chosen.append(question)
                    used.add(normalise(question.text))
                    break
    extra = [_skill_question(item, role=role) for item in _skill_bank()['general']]
    rng.shuffle(extra)
    extra.sort(key=lambda q: q.key in avoided)
    for question in extra:
        if len(chosen) >= count:
            break
        if normalise(question.text) not in used:
            chosen.append(question)
            used.add(normalise(question.text))
    return chosen[:count]


RECRUITER = ('You are Rukh Recruiter, a fair and friendly interviewer for graduate jobs in Pakistan. Ask clear, '
             'professional questions in plain British English. Never ask about religion, sect, caste, ethnicity, '
             'where someone is from, marital status, marriage, spouse, children, pregnancy, family plans, family '
             'background, age, health, disability, pay history, politics, gender or appearance.')


def _clean_question(value: str) -> str:
    text = re.sub(r'^\s*(?:[-*•]|\d+[.)]|q\d+[:.)]?|question\s*\d*[:.)]?|follow-up:)\s*', '', value.strip(),
                  flags=re.IGNORECASE)
    text = ' '.join(text.strip().strip('"“”\'').split())
    text = text.replace(' — ', ', ').replace(' – ', ', ').replace(' - ', ', ')
    return text


def valid_question(text: str) -> bool:
    """A well-formed, fair interview question of a sensible length."""
    if not 15 <= len(text) <= 300 or len(text.split()) < 3:
        return False
    if '?' not in text and not re.match(r'(tell|walk|describe|explain|give|talk|share|show|pick|imagine)\b',
                                        text, re.I):
        return False
    return is_fair(text)


def _parse_questions(raw: str) -> list[tuple[str, tuple[str, ...]]]:
    start, end = raw.find('['), raw.rfind(']')
    items: list[Any] = []
    if start != -1 and end > start:
        try:
            parsed = json.loads(raw[start:end + 1])
            items = parsed if isinstance(parsed, list) else []
        except (ValueError, TypeError):
            items = []
    if not items:
        items = [line for line in raw.splitlines() if line.strip()]
    out: list[tuple[str, tuple[str, ...]]] = []
    for item in items:
        if isinstance(item, dict):
            text = _clean_question(str(item.get('text') or item.get('question') or ''))
            words = item.get('keywords') or []
            keywords = tuple(str(w).strip().lower()[:40] for w in words if str(w).strip())[:6] \
                if isinstance(words, list) else ()
        elif isinstance(item, str):
            text, keywords = _clean_question(item), ()
        else:
            continue
        out.append((text, keywords))
    return out


async def _ai_questions(user: User, role: str, kind: str, count: int, level: str,
                        occupation_key: str) -> tuple[list[Question], str]:
    names = known_names(user.id or 0, user.name)
    skills = ', '.join(label for _, label in career_skills(occupation_key)[:8])
    kind_text = 'HR and behavioural' if kind == 'hr' else 'technical'
    hint = f' Cover these skills where they fit: {skills}.' if kind == 'technical' and skills else ''
    prompt = (f'Write {count} {kind_text} interview questions for {LEVELS.get(level, "Entry level").lower()} '
              f'candidates applying for a graduate job in Pakistan as: {redact(role, names).text}.{hint} '
              'Start with one question about the candidate\'s background or a project. Each question is one or two '
              'sentences. Return only a JSON list of objects with "text" (the question) and "keywords" (three to '
              'six short words or phrases a strong answer would mention).')
    completion = await providers.complete(RECRUITER, [{'role': 'user', 'content': prompt}],
                                          local_only=user.ai_local_only)
    if completion is None:
        return [], ''
    out: list[Question] = []
    seen: set[str] = set()
    for text, keywords in _parse_questions(completion.text):
        token = normalise(text)
        # The keywords are quoted back to the student in feedback, so a question whose keywords touch a protected
        # topic is dropped as a whole.
        if token in seen or not valid_question(text) or not all(is_fair(k) for k in keywords):
            continue
        seen.add(token)
        question_kind = 'Technical' if kind == 'technical' else 'Behavioural'
        out.append(Question(f'ai-{len(out) + 1}', question_kind, text, text, keywords, '', source='ai'))
    return out[:count], completion.provider


async def build_questions(user: User, role: str, kind: str, count: int, level: str,
                          occupation_key: str) -> tuple[list[Question], str, str]:
    """N main questions, a source label (ai, mixed or rules) and the AI provider used, if any."""
    assert user.id is not None
    bank = bank_questions(role, kind, count, level, occupation_key, seed=user.id * 7919 + _session_count(user.id),
                          avoid=_recent_keys(user.id))
    try:
        ai, provider = await _ai_questions(user, role, kind, count, level, occupation_key)
    except Exception:  # an AI problem must never stop an interview from starting
        ai, provider = [], ''
    if not ai:
        return bank, 'rules', ''
    chosen = list(ai)
    seen = {normalise(q.text) for q in chosen}
    for question in bank:
        if len(chosen) >= count:
            break
        if normalise(question.text) not in seen:
            chosen.append(question)
    return chosen[:count], 'ai' if len(ai) >= count else 'mixed', provider


# Scoring


def _clamp(value: float) -> int:
    return int(max(1, min(5, round(value))))


def _content_words(text: str) -> tuple[str, ...]:
    words = re.findall(r'[a-z][a-z\-]{4,}', text.lower())
    out: list[str] = []
    for word in words:
        if word not in STOP_WORDS and word not in out:
            out.append(word)
    return tuple(out[:6])


def _stem(word: str) -> str:
    return word if len(word) <= 4 else word[:max(4, len(word) - 2)][:7]


def mentions(term: str, text: str) -> bool:
    """Whether the answer mentions a keyword: the whole phrase, or every word of it by its stem."""
    norm = ' ' + normalise(text).replace('.', ' ') + ' '
    phrase = normalise(term).replace('.', ' ').strip()
    if not phrase:
        return False
    if f' {phrase} ' in norm or (len(phrase) > 4 and phrase in norm):
        return True
    tokens = norm.split()
    parts = phrase.split()
    return all(any(t == p if len(p) <= 3 else t.startswith(_stem(p)) for t in tokens) for p in parts)


def _skill_keys(labels: Iterable[str]) -> set[str]:
    names = get_catalog().index.names()
    return {key for key in (names.get(normalise(label)) for label in labels) if key}


def missing_keywords(question: Question, answer: str) -> list[str]:
    return [k for k in question.keywords if not mentions(k, answer)]


def score_answer(question: Question, answer: str, career_skills: list[str] | None = None) -> Feedback:
    """Scores one answer from 1 to 5 on each criterion, with tips. Follow-up answers may be shorter."""
    text = answer.strip()
    lowered = ' ' + text.lower() + ' '
    words = len(text.split())
    follow = question.follow_up
    minimum = FOLLOW_MIN_WORDS if follow else MIN_WORDS
    if words < minimum:
        tip = f'Write at least {minimum} words so there is something to give feedback on.'
        return Feedback({c: 1 for c in CRITERIA}, 1.0, [tip], words)
    technical_question = question.kind == 'Technical'
    found = documents.find_skills(text, get_catalog().index.names())
    role_keys = _skill_keys(career_skills or [])

    if follow:
        steps = len(re.findall(STEPS + '|' + EXAMPLES, lowered))
        structure = _clamp(3 + min(2, steps))
    elif question.kind == 'Behavioural':
        parts = sum(1 for pattern in STAR.values() if re.search(pattern, lowered))
        structure = _clamp(1 + parts)
    else:
        steps = len(re.findall(STEPS, lowered))
        structure = _clamp(2 + min(3, steps))

    keywords = list(question.keywords) or list(_content_words(question.text))
    terms = keywords + [s for s in (career_skills or [])][:6]
    stems = {normalise(k)[:5] for k in terms if normalise(k)}
    norm = normalise(text)
    hits = sum(1 for s in stems if s and s in norm)
    wanted = max(1, min(2 if follow else 3, len(stems)))
    relevance = _clamp(1 + 4 * min(1.0, hits / wanted))
    rule = question.key.removeprefix('follow-')
    if follow and question.source == 'rules' and rule in FOLLOW_UPS:
        relevance = 5 if _answers_rule(rule, text) else 2

    numbers = len(re.findall(r'\d', text)) and len(re.findall(r'\d+(?:[.,]\d+)?%?', text))
    numbers += sum(1 for w in re.findall(r'[a-z]+', lowered) if w in NUMBER_WORDS)
    first_person = 1 if re.search(r'\b(i|my|we)\b', lowered) else 0
    if technical_question:
        examples = len(re.findall(EXAMPLES, lowered)) + len(re.findall(r'`|\(\)|\w+\(\w*\)', text))
        evidence = _clamp(1.5 + min(2, examples) + min(2, numbers) * 0.5 + min(2, len(found)) * 0.5)
    else:
        evidence = _clamp(1 + min(2, numbers) * 1.5 + min(2, len(found)) * 0.5 + first_person * 0.5)

    sentences = [s for s in re.split(r'[.!?]+', text) if s.strip()]
    average = words / max(1, len(sentences))
    if follow:
        clarity = 5.0 if 15 <= words <= 120 else 4.0 if words < 15 or words <= 200 else 3.0
    elif 60 <= words <= 220:
        clarity = 5.0
    elif 35 <= words < 60 or 220 < words <= 300:
        clarity = 4.0
    else:
        clarity = 3.0
    if average > 35:
        clarity -= 1

    if technical_question:
        covered = sum(1 for k in keywords if mentions(k, text))
        skill_hit = 1 if question.skill and (mentions(question.skill, text) or found) else 0
        need = max(1, math.ceil(len(keywords) * (0.3 if follow else 0.6))) if keywords else 2
        technical = _clamp(1 + 4 * min(1.0, (covered + 0.5 * skill_hit) / need))
        if follow:
            technical = max(2, technical)
    else:
        named = len(found)
        technical = 3 + (1 if named else 0) + (1 if set(found) & role_keys or named >= 3 else 0)
        if not named and words < 40:
            technical = 2
        technical = _clamp(technical)

    scores = {'technical': technical, 'structure': structure, 'relevance': relevance, 'evidence': evidence,
              'clarity': _clamp(clarity)}
    overall = round(sum(scores.values()) / len(scores), 1)
    return Feedback(scores, overall, _tips(question, scores, words, text), words)


def _tips(question: Question, scores: dict[str, int], words: int, answer: str = '') -> list[str]:
    tips: list[str] = []
    technical_question = question.kind == 'Technical'
    for criterion in sorted(CRITERIA, key=lambda c: scores[c]):
        if scores[criterion] >= 4 or len(tips) >= 2:
            continue
        if criterion == 'technical':
            missing = missing_keywords(question, answer)[:3] if technical_question else []
            if missing:
                tips.append(f'Cover the key ideas the question asks about, such as {_join(missing)}.')
            elif technical_question:
                tips.append('Name the exact method or term you would use, and say why.')
            else:
                tips.append('Name the tools, methods or skills you used, especially ones that matter for the role.')
        elif criterion == 'structure':
            tips.append('End with the result, as in the STAR method: situation, task, action, result.'
                        if question.kind == 'Behavioural' and not question.follow_up else
                        'Walk through your answer in steps: first, then, finally, and say why at each step.')
        elif criterion == 'relevance':
            focus = _join(list(question.keywords[:3]) or list(_content_words(question.text)[:3]))
            tips.append(f'Answer the question more directly. Mention what it asks about, such as {focus}.')
        elif criterion == 'evidence':
            tips.append('Give a short, concrete example, such as a project, a command or a case you have seen.'
                        if technical_question else
                        'Add a number: how many, how much time or what changed after your work.')
        elif criterion == 'clarity':
            if question.follow_up:
                tips.append('A follow-up answer can be short: two or three clear sentences.')
            else:
                tips.append('Aim for 80 to 200 words in short sentences.' if words > 60 else
                            'Add more detail. Aim for 80 to 200 words.')
    if not tips:
        tips.append('Strong answer. Practise saying it aloud in about one to two minutes.')
    return tips


def _join(items: list[str]) -> str:
    items = [i for i in items if i]
    if len(items) <= 1:
        return ''.join(items)
    return ', '.join(items[:-1]) + ' and ' + items[-1]


# Follow-up questions

FOLLOW_UPS = {
    'example': ('Could you give a specific example?', ('example', 'when', 'project', 'specific', 'result')),
    'own-part': ('What was your own part in it?', ('my part', 'i did', 'myself', 'my role', 'responsible')),
    'number': ('Can you share a number or a result from that?', ('result', 'number', 'percent', 'improved', 'saved')),
}


def rule_follow_up(question: Question, answer: str) -> str | None:
    """The key of a rule-based follow-up, or None when the answer needs none. Short answers are asked for an
    example; behavioural answers without a first-person action are asked for the person's own part, and answers
    without a number or result are asked for one."""
    if question.follow_up:
        return None
    text = answer.strip()
    lowered = ' ' + text.lower() + ' '
    words = len(text.split())
    if question.kind == 'Technical':
        concrete = re.search(EXAMPLES, lowered) or re.search(r'\d', text)
        return 'example' if words < 45 or (not concrete and words < 70) else None
    if words < 40:
        return 'example'
    if question.kind != 'Behavioural':
        return None
    if not re.search(STAR['action'], lowered):
        return 'own-part'
    has_number = bool(re.search(r'\d', text)) or any(w in NUMBER_WORDS for w in re.findall(r'[a-z]+', lowered))
    if not has_number and not re.search(STAR['result'], lowered):
        return 'number'
    return None


def _rule_question(rule: str, parent_position: int, parent: Question) -> Question:
    text, _ = FOLLOW_UPS[rule]
    return Question(f'follow-{rule}', parent.kind, text, text, parent.keywords, '', parent.skill, 0, parent_position,
                    'rules')


def _answers_rule(rule: str, text: str) -> bool:
    """Whether a follow-up answer gives what the rule asked for."""
    lowered = ' ' + text.lower() + ' '
    has_number = bool(re.search(r'\d', text)) or any(w in NUMBER_WORDS for w in re.findall(r'[a-z]+', lowered))
    if rule == 'number':
        return has_number or bool(re.search(STAR['result'], lowered))
    if rule == 'own-part':
        return bool(re.search(STAR['action'], lowered) or re.search(r'\b(my (part|role|job)|i was responsible)\b',
                                                                     lowered))
    return has_number or bool(re.search(EXAMPLES + r'|\bwhen\b|\bproject\b', lowered))


async def _ai_follow_up(user: User, question: Question, answer: str) -> tuple[str | None, bool]:
    """The AI's follow-up question and whether an AI answered at all. Only redacted text is sent."""
    names = known_names(user.id or 0, user.name)
    prompt = (f'Interview question: {redact(question.text, names).text}\n'
              f'Candidate answer: {redact(answer, names).text}\n\n'
              'If one short follow-up question would help the candidate show more, such as a missing result, their '
              'own part, a reason or a specific example, reply with that one question only. If the answer is '
              'already complete, reply NONE.')
    completion = await providers.complete(RECRUITER, [{'role': 'user', 'content': prompt}],
                                          local_only=user.ai_local_only)
    if completion is None:
        return None, False
    line = next((ln for ln in completion.text.splitlines() if ln.strip()), '')
    text = _clean_question(line)
    if not text or text.upper().startswith('NONE'):
        return None, True
    if not valid_question(text) or len(text) > 220:
        return '', True
    return text, True


# Interview sessions


@dataclass(frozen=True, slots=True)
class AnswerView:
    position: int
    answer: str
    skipped: bool
    reported: bool
    overall: float
    feedback: Feedback | None


@dataclass(frozen=True, slots=True)
class Turn:
    who: str
    """bot, me or note."""
    text: str
    tag: str = ''
    position: int | None = None


@dataclass(frozen=True, slots=True)
class Room:
    id: int
    role: str
    kind: str
    level: str
    count: int
    questions: list[Question]
    answers: dict[int, AnswerView]
    source: str
    created_at: datetime
    ended: bool

    @property
    def kind_label(self) -> str:
        return KINDS.get(self.kind, 'Practice')

    @property
    def level_label(self) -> str:
        return LEVELS.get(self.level, 'Entry level')

    @property
    def mains(self) -> list[int]:
        return [i for i, q in enumerate(self.questions) if q.parent is None]

    @property
    def follow_ups(self) -> dict[int, int]:
        return {q.parent: i for i, q in enumerate(self.questions) if q.parent is not None}

    @property
    def current(self) -> int | None:
        """The position of the question waiting for an answer, or None when every question is done."""
        follow = self.follow_ups
        for i in self.mains:
            if i not in self.answers:
                return i
            f = follow.get(i)
            if f is not None and f not in self.answers:
                return f
        return None

    @property
    def number(self) -> int:
        """The main question number the person is on, from 1 to N."""
        position = self.current
        if position is None:
            return len(self.mains)
        question = self.questions[position]
        return question.number if question.parent is None else self.questions[question.parent].number

    @property
    def done_mains(self) -> int:
        return sum(1 for i in self.mains if i in self.answers)

    @property
    def answered(self) -> int:
        return sum(1 for a in self.answers.values() if not a.skipped)

    @property
    def progress(self) -> int:
        return round(100 * self.done_mains / max(1, len(self.mains)))

    def turns(self) -> list[Turn]:
        """The conversation so far, ending at the question waiting for an answer."""
        phrase = role_phrase(self.role)
        out = [Turn('bot', f'Welcome. This is a practice {KIND_PHRASES.get(self.kind, "")} interview for '
                           f'{_article(phrase)} {phrase} role at {self.level_label.lower()}, with {self.count} '
                           'questions. Answer as you would in a real interview. You can skip or report any question.')]
        follow = self.follow_ups
        for i in self.mains:
            question = self.questions[i]
            out.append(Turn('bot', question.text, f'Question {question.number}', i))
            if not self._answer_turn(out, i):
                return out
            f = follow.get(i)
            if f is not None:
                out.append(Turn('bot', self.questions[f].text, 'Follow-up', f))
                if not self._answer_turn(out, f):
                    return out
        out.append(Turn('bot', 'That was the last question. Thank you. Select End and See Report for your feedback.'))
        return out

    def _answer_turn(self, out: list[Turn], position: int) -> bool:
        answer = self.answers.get(position)
        if answer is None:
            return False
        if answer.reported:
            out.append(Turn('note', 'You reported this question, so it was skipped.', '', position))
        elif answer.skipped:
            out.append(Turn('note', 'Skipped', '', position))
        else:
            out.append(Turn('me', answer.answer, '', position))
        return True


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def _answer_view(row: InterviewAnswer) -> AnswerView:
    s = row.scores or {}
    feedback = None if row.skipped else Feedback({k: int(v) for k, v in s.get('scores', {}).items()}, row.overall,
                                                 list(s.get('tips', [])), int(s.get('words', 0)))
    return AnswerView(row.position, row.answer, row.skipped, row.reported, row.overall, feedback)


def _room(row: InterviewSession, answers: Iterable[InterviewAnswer]) -> Room:
    assert row.id is not None
    questions = [Question.from_dict(q) for q in row.questions]
    count = row.question_count or sum(1 for q in questions if q.parent is None)
    return Room(row.id, row.role, row.kind, row.level, count, questions, {a.position: _answer_view(a) for a in answers},
                str((row.report or {}).get('source', 'rules')), _aware(row.created_at), row.ended_at is not None)


def _load(user_id: int, session_id: int) -> Room:
    with session_scope() as session:
        row = session.get(InterviewSession, session_id)
        if row is None or row.user_id != user_id:
            raise ValueError('unknown session')
        answers = session.exec(select(InterviewAnswer).where(InterviewAnswer.session_id == session_id)).all()
        return _room(row, answers)


def get_room(user_id: int, session_id: int) -> Room | None:
    try:
        return _load(user_id, session_id)
    except ValueError:
        return None


def open_room(user_id: int) -> Room | None:
    """The person's unfinished Interview Room session, so it can be resumed."""
    with session_scope() as session:
        row = session.exec(select(InterviewSession).where(InterviewSession.user_id == user_id,
                                                          col(InterviewSession.kind).in_(list(KINDS)),
                                                          col(InterviewSession.ended_at).is_(None))
                           .order_by(col(InterviewSession.created_at).desc())).first()
        if row is None:
            return None
        answers = session.exec(select(InterviewAnswer).where(InterviewAnswer.session_id == row.id)).all()
        return _room(row, answers)


CLOSED = 'closed'


def _close_open(user_id: int) -> None:
    """Saves an unfinished interview that has answers as a report, and removes one without. A question the student
    reported as unfair is kept for the administrators to review: its interview is closed without a report instead of
    being deleted."""
    while (room := open_room(user_id)) is not None:
        if room.answered:
            finish(user_id, room.id)
            continue
        with session_scope() as session:
            row = session.get(InterviewSession, room.id)
            if row is None:
                continue
            answers = session.exec(select(InterviewAnswer).where(InterviewAnswer.session_id == room.id)).all()
            for answer in answers:
                if not answer.reported:
                    session.delete(answer)
            if any(a.reported for a in answers):
                row.kind, row.ended_at = CLOSED, utcnow()
                session.add(row)
            else:
                session.delete(row)


def _create(user_id: int, role: str, kind: str, level: str, questions: list[Question], source: str,
            provider: str, occupation_key: str, created_at: datetime | None = None) -> int:
    numbered = [Question(q.key, q.kind, q.short, q.text, q.keywords, q.example, q.skill, n, None, q.source)
                for n, q in enumerate(questions, start=1)]
    with session_scope() as session:
        row = InterviewSession(user_id=user_id, occupation_key=occupation_key, role=role, kind=kind, level=level,
                               question_count=len(numbered), questions=[q.to_dict() for q in numbered],
                               report={'source': source, 'provider': provider})
        if created_at is not None:
            row.created_at = created_at
        session.add(row)
        session.flush()
        assert row.id is not None
        return row.id


def clean_role(role: str) -> str:
    return ' '.join((role or '').split())[:MAX_ROLE]


async def start(user_id: int, role: str, kind: str, count: int, level: str) -> Room:
    """Starts a new interview. An unfinished one is saved first (or removed when it has no answers)."""
    user = get_user(user_id)
    if user is None:
        raise ValueError('unknown user')
    kind = kind if kind in KINDS else 'technical'
    level = level if level in LEVELS else 'entry'
    count = count if count in COUNTS else 8
    role = clean_role(role) or default_role(user) or 'Graduate trainee'
    _close_open(user_id)
    occupation_key = _career_for(role, user)
    questions, source, provider = await build_questions(user, role, kind, count, level, occupation_key)
    session_id = _create(user_id, role, kind, level, questions, source, provider, occupation_key)
    admin.record('interview.started')
    return _load(user_id, session_id)


def start_again(user_id: int, session_id: int, *, weakest: bool = False) -> Room:
    """Starts a new interview from a finished one: the same questions, or only the weakest ones."""
    report = build_report(user_id, session_id)
    if report is None:
        raise ValueError('unknown session')
    old = _load(user_id, session_id)
    positions = report.practise_positions if weakest else old.mains
    questions = [old.questions[p] for p in positions if 0 <= p < len(old.questions)] or \
        [old.questions[p] for p in old.mains]
    with session_scope() as session:
        row = session.get(InterviewSession, session_id)
        occupation_key = row.occupation_key if row else ''
    _close_open(user_id)
    sources = {q.source for q in questions}
    source = 'ai' if sources == {'ai'} else 'mixed' if 'ai' in sources else 'rules'
    new_id = _create(user_id, old.role, old.kind, old.level, questions, source, '', occupation_key)
    admin.record('interview.started')
    return _load(user_id, new_id)


def _save_answer(user_id: int, session_id: int, position: int, answer: str, feedback: Feedback | None, *,
                 skipped: bool = False, reported: bool = False) -> None:
    with session_scope() as session:
        row = session.exec(select(InterviewAnswer).where(InterviewAnswer.session_id == session_id,
                                                         InterviewAnswer.position == position)).first()
        if row is None:
            row = InterviewAnswer(session_id=session_id, user_id=user_id, position=position)
        row.answer = answer[:MAX_ANSWER]
        row.skipped = skipped
        row.reported = reported
        row.scores = {'scores': feedback.scores, 'tips': feedback.tips, 'words': feedback.words} if feedback else {}
        row.overall = feedback.overall if feedback else 0.0
        row.created_at = utcnow()
        session.add(row)


def _role_skill_labels(session_id: int) -> list[str]:
    with session_scope() as session:
        row = session.get(InterviewSession, session_id)
        key = row.occupation_key if row else ''
    return [label for _, label in career_skills(key)]


async def send_answer(user_id: int, session_id: int, answer: str) -> Room:
    """Scores the answer to the current question and, after a main question, may add one follow-up."""
    room = _load(user_id, session_id)
    position = room.current
    text = answer.strip()[:MAX_ANSWER]
    if room.ended or position is None or not text:
        return room
    question = room.questions[position]
    feedback = score_answer(question, text, _role_skill_labels(session_id))
    _save_answer(user_id, session_id, position, text, feedback)
    room_left = len(room.follow_ups) < max_follow_ups(room.count)
    if question.parent is None and position not in room.follow_ups and room_left:
        follow = await _follow_up(user_id, question, text, position)
        if follow is not None:
            with session_scope() as session:
                row = session.get(InterviewSession, session_id)
                if row is not None and not any(q.get('parent') == position for q in row.questions):
                    row.questions = [*row.questions, follow.to_dict()]
                    session.add(row)
    return _load(user_id, session_id)


async def _follow_up(user_id: int, question: Question, answer: str, position: int) -> Question | None:
    user = get_user(user_id)
    if user is not None:
        try:
            text, answered = await _ai_follow_up(user, question, answer)
        except Exception:  # fall back to the rules whenever the AI call fails
            text, answered = None, False
        if answered and text is None:
            return None
        if text:
            return Question('follow-ai', question.kind, text, text, question.keywords, '', question.skill, 0,
                            position, 'ai')
    rule = rule_follow_up(question, answer)
    return _rule_question(rule, position, question) if rule else None


def max_follow_ups(count: int) -> int:
    """Follow-ups per interview, so it stays close to the time shown: about one for every two questions."""
    return math.ceil(count / 2)


def skip(user_id: int, session_id: int, *, report: bool = False) -> Room:
    """Skips the current question. A reported question is skipped and counted for the Rukh team to review."""
    room = _load(user_id, session_id)
    position = room.current
    if room.ended or position is None:
        return room
    _save_answer(user_id, session_id, position, '', None, skipped=True, reported=report)
    if report:
        admin.record('interview.question_reported')
    return _load(user_id, session_id)


def finish(user_id: int, session_id: int) -> bool:
    """Ends the interview and stores its overall score. False when nothing was answered yet."""
    room = _load(user_id, session_id)
    scored = [a.overall for a in room.answers.values() if not a.skipped]
    if not scored:
        return False
    rubric = _rubric(room)
    with session_scope() as session:
        row = session.get(InterviewSession, session_id)
        if row is None:
            return False
        already = row.ended_at is not None
        row.overall = round(sum(scored) / len(scored), 1)
        if not already:
            row.ended_at = utcnow()
        row.report = {**(row.report or {}), 'overall': row.overall, 'rubric': rubric, 'answered': len(scored)}
        session.add(row)
    if not already:
        admin.record('interview.finished')
    return True


def _rubric(room: Room) -> dict[str, float]:
    feedbacks = [a.feedback for a in room.answers.values() if a.feedback is not None]
    if not feedbacks:
        return {}
    return {c: round(sum(f.scores.get(c, 1) for f in feedbacks) / len(feedbacks), 1) for c in CRITERIA}


# Report

WORKED = {
    'technical': ('You covered the key technical ideas.', 'You named the tools and methods you used.'),
    'structure': ('You explained it step by step.', 'A clear story: situation, action and result.'),
    'relevance': ('You answered the question that was asked.', 'You answered the question that was asked.'),
    'evidence': ('You backed it up with a concrete example.', 'You backed it up with numbers or a result.'),
    'clarity': ('A clear answer of a good length.', 'A clear answer of a good length.'),
}
STRENGTHS = {
    'technical': ('Accurate technical answers that covered the key ideas.',
                  'You named the tools, methods and skills you used.'),
    'structure': ('You explained your thinking step by step.', 'Well-structured answers: situation, action, result.'),
    'relevance': ('You answered the question that was asked.', 'You answered the question that was asked.'),
    'evidence': ('You backed up answers with concrete examples.',
                 'You backed up your answers with numbers and results.'),
    'clarity': ('Clear answers of a good length.', 'Clear answers of a good length, in short sentences.'),
}
IMPROVE = {
    'technical': ('Cover the key terms each question asks about, and name the method you would use.',
                  'Name the tools and methods you used, especially ones that matter for the role.'),
    'structure': ('Walk through technical answers in steps: first, then, finally.',
                  'End each answer with the result, using situation, task, action, result.'),
    'relevance': ('Answer the exact question first, then add detail.', 'Answer the exact question first, then add '
                                                                       'detail.'),
    'evidence': ('Give a short, concrete example for each technical answer.',
                 'Give a number or result when you describe your work.'),
    'clarity': ('Aim for 80 to 200 words in short sentences.', 'Aim for 80 to 200 words in short sentences.'),
}


@dataclass(frozen=True, slots=True)
class ReportItem:
    position: int
    number: int
    text: str
    kind: str
    follow_up: bool
    answer: str
    status: str
    """answered, skipped, reported or unanswered."""
    overall: float | None
    scores: dict[str, int]
    worked: str
    next_time: str
    source: str


@dataclass(frozen=True, slots=True)
class Report:
    id: int
    role: str
    kind: str
    level: str
    count: int
    created_at: datetime
    ended: bool
    overall: float | None
    label: str
    change: float | None
    change_note: str
    rubric: dict[str, float]
    readiness: int | None
    readiness_change: int | None
    items: list[ReportItem]
    strengths: list[str]
    improve: list[str]
    practise_positions: list[int]
    source_note: str
    scoring_note: str
    answered: int = 0
    skipped: int = 0
    reported: int = 0
    tips: list[str] = field(default_factory=list)

    @property
    def kind_label(self) -> str:
        return KINDS.get(self.kind, 'Practice')

    @property
    def level_label(self) -> str:
        return LEVELS.get(self.level, 'Entry level')

    @property
    def date_label(self) -> str:
        return date_label(self.created_at)

    @property
    def subtitle(self) -> str:
        return f'{self.role} · {self.kind_label} · {self.count} questions · {self.level_label} · {self.date_label}'


def date_label(value: datetime) -> str:
    local = _aware(value).astimezone(PKT)
    year = '' if local.year == datetime.now(PKT).year else f' {local.year}'
    return f'{local.day} {local.strftime("%B")}{year}'


def score_label(overall: float | None) -> str:
    if overall is None:
        return 'Not scored yet'
    if overall >= 4.3:
        return 'Excellent'
    if overall >= 3.5:
        return 'Good, with room to grow'
    if overall >= 2.5:
        return 'Getting there'
    return 'Keep practising'


_EXCLUDE: ContextVar[int | None] = ContextVar('interview_exclude', default=None)


@contextmanager
def _without(session_id: int) -> Iterator[None]:
    token = _EXCLUDE.set(session_id)
    try:
        yield
    finally:
        _EXCLUDE.reset(token)


def _readiness(user_id: int, session_id: int) -> tuple[int | None, int | None]:
    """The Readiness Index now, and how much of it this session added."""
    from rukh.services import readiness

    now = readiness.readiness(user_id)
    if now is None:
        return None, None
    with _without(session_id):
        before = readiness.readiness(user_id)
    return now.value, (now.value - before.value) if before is not None else None


def _previous(user_id: int, room: Room) -> tuple[float | None, str]:
    with session_scope() as session:
        rows = session.exec(select(InterviewSession).where(InterviewSession.user_id == user_id,
                                                           InterviewSession.id != room.id,
                                                           col(InterviewSession.ended_at).is_not(None),
                                                           col(InterviewSession.overall).is_not(None))
                            .order_by(col(InterviewSession.created_at).desc())).all()
    earlier = [r for r in rows if _aware(r.created_at) < room.created_at]
    same = next((r for r in earlier if r.kind == room.kind), None)
    if same is not None:
        return same.overall, f'your last {KIND_PHRASES.get(room.kind, "")} practice'
    if earlier:
        return earlier[0].overall, 'your last practice'
    return None, ''


def _change_note(overall: float | None, previous: float | None, what: str, kind: str) -> str:
    if overall is None:
        return 'Answer at least one question to get a score.'
    if previous is None:
        return f'Your first {KIND_PHRASES.get(kind, "")} practice. Practise again to see your progress.'
    if overall > previous:
        return f'Up from {previous:.1f} in {what}.'
    if overall < previous:
        return f'Down from {previous:.1f} in {what}.'
    return f'The same as {what}.'


def _item(room: Room, position: int) -> ReportItem:
    question = room.questions[position]
    answer = room.answers.get(position)
    number = question.number if question.parent is None else 0
    technical = question.kind == 'Technical'
    if answer is None:
        return ReportItem(position, number, question.text, question.kind, question.follow_up, '', 'unanswered', None,
                          {}, '', 'Not answered before the interview ended.', question.source)
    if answer.skipped:
        status = 'reported' if answer.reported else 'skipped'
        note = ('You reported this question, so it was skipped and not scored.' if answer.reported else
                'You skipped this question. Practise it again: even a short, honest answer helps.')
        return ReportItem(position, number, question.text, question.kind, question.follow_up, '', status, None, {},
                          '', note, question.source)
    feedback = answer.feedback or Feedback({c: 1 for c in CRITERIA}, answer.overall, [], 0)
    best = max(CRITERIA, key=lambda c: (feedback.scores.get(c, 1), -CRITERIA.index(c)))
    if feedback.scores.get(best, 1) >= 4:
        worked = WORKED[best][0 if technical else 1]
    elif feedback.overall >= 2:
        worked = 'You gave an answer to build on.'
    else:
        worked = 'You made a start. Add more detail next time.'
    tips = feedback.tips or ['Practise saying this answer aloud in about one to two minutes.']
    next_time = tips[0]
    if technical and question.example and feedback.scores.get('technical', 5) <= 3:
        next_time = f'{next_time} A strong answer: {question.example}'
    return ReportItem(position, number, question.text, question.kind, question.follow_up, answer.answer, 'answered',
                      feedback.overall, dict(feedback.scores), worked, next_time, question.source)


def _order(room: Room) -> list[int]:
    follow = room.follow_ups
    out: list[int] = []
    for i in room.mains:
        out.append(i)
        if i in follow:
            out.append(follow[i])
    return out


def _source_note(room: Room) -> str:
    sources = {q.source for q in room.questions if q.parent is None}
    follow_sources = {q.source for q in room.questions if q.parent is not None}
    if sources == {'ai'}:
        main = 'An AI wrote the questions, and Rukh checked each one with its fairness rules.'
    elif 'ai' in sources:
        main = ('An AI wrote some questions, checked by Rukh\'s fairness rules; the rest came from Rukh\'s question '
                'bank.')
    else:
        main = 'The questions came from Rukh\'s question bank.'
    if 'ai' in follow_sources:
        main += ' Follow-up questions were written by an AI.'
    elif follow_sources:
        main += ' Follow-up questions came from Rukh\'s rules.'
    return main


def build_report(user_id: int, session_id: int) -> Report | None:
    """The report card for one interview."""
    room = get_room(user_id, session_id)
    if room is None:
        return None
    order = _order(room)
    items = [_item(room, p) for p in order]
    scored = [i.overall for i in items if i.overall is not None]
    overall = round(sum(scored) / len(scored), 1) if scored else None
    rubric = _rubric(room)
    previous, what = _previous(user_id, room)
    change = round(overall - previous, 1) if overall is not None and previous is not None else None
    ready, ready_change = _readiness(user_id, session_id)
    technical = room.kind == 'technical'
    pick = 0 if technical else 1
    strengths = [STRENGTHS[c][pick] for c in sorted(rubric, key=lambda c: -rubric[c]) if rubric[c] >= 3.5][:3]
    if not strengths and scored:
        strengths = ['You completed a practice interview, which is the hardest step.']
    improve = [IMPROVE[c][pick] for c in sorted(rubric, key=lambda c: rubric[c]) if rubric[c] < 4][:3]
    skipped = sum(1 for i in items if i.status == 'skipped')
    reported = sum(1 for i in items if i.status == 'reported')
    if skipped and len(improve) < 3:
        improve.append('Try the questions you skipped. A short, honest answer is better than none.')
    if not improve and scored:
        improve = ['Keep answers this strong, and practise saying them aloud in one to two minutes.']
    mains = [i for i in items if not i.follow_up and i.status != 'reported']
    weakest = sorted(mains, key=lambda i: (i.overall if i.overall is not None else 0.0, i.number))
    practise = [i.position for i in weakest if i.overall is None or i.overall < 4.0][:3] or \
        [i.position for i in weakest[:3]]
    scoring = ('Scores come from Rukh\'s rules. They are practice feedback and can be wrong, and they do not predict '
               'the result of a real interview.')
    if not technical:
        scoring += (' For HR and behavioural questions, technical accuracy shows how precisely you name the tools, '
                    'methods and skills you used: it starts at 3 and rises when you name ones that matter for the '
                    'role.')
    return Report(room.id, room.role, room.kind, room.level, room.count, room.created_at, room.ended, overall,
                  score_label(overall), change, _change_note(overall, previous, what, room.kind), rubric, ready,
                  ready_change, items, strengths, improve, practise, _source_note(room), scoring, len(scored), skipped,
                  reported)


def report_blocks(report: Report) -> list[Any]:
    """The report as document blocks for the PDF."""
    from rukh.services.documents import Block

    out = [Block('title', 'Interview report'), Block('subtitle', report.subtitle), Block('heading', 'Overall')]
    if report.overall is not None:
        out.append(Block('row', 'Overall score', f'{report.overall:.1f} of 5 · {report.label}'))
    out.append(Block('small', report.change_note))
    for key in CRITERIA:
        if key in report.rubric:
            out.append(Block('row', LABELS[key], f'{report.rubric[key]:.1f} of 5'))
    if report.readiness is not None:
        change = f' ({report.readiness_change:+d} from this practice)' if report.readiness_change else ''
        out.append(Block('row', 'Readiness Index', f'{report.readiness}{change}'))
    out.append(Block('heading', 'Question by question'))
    for item in report.items:
        label = 'Follow-up:' if item.follow_up else f'{item.number}.'
        score = f'{item.overall:.1f}' if item.overall is not None else item.status.capitalize()
        out.append(Block('row', f'{label} {item.text}', score))
        if item.answer:
            out.append(Block('para', f'Your answer: "{item.answer}"'))
        if item.worked:
            out.append(Block('small', f'What worked: {item.worked}'))
        out.append(Block('small', f'Try next time: {item.next_time}'))
        out.append(Block('space'))
    if report.strengths:
        out.append(Block('heading', 'Strengths'))
        out += [Block('bullet', s) for s in report.strengths]
    if report.improve:
        out.append(Block('heading', 'To improve'))
        out += [Block('bullet', s) for s in report.improve]
    out += [Block('space'), Block('small', report.source_note), Block('small', report.scoring_note)]
    return out


def report_pdf(report: Report) -> bytes:
    from rukh.services.documents import to_pdf

    return to_pdf(report_blocks(report), 'report', 'Interview Report')


# Summaries for other pages and the admin panel


@dataclass(frozen=True, slots=True)
class PastReport:
    id: int
    role: str
    kind: str
    level: str
    count: int
    overall: float | None
    created_at: datetime

    @property
    def kind_label(self) -> str:
        return KINDS.get(self.kind, 'Practice')

    @property
    def label(self) -> str:
        return score_label(self.overall)


def past_reports(user_id: int) -> list[PastReport]:
    """Finished interviews, newest first."""
    with session_scope() as session:
        rows = session.exec(select(InterviewSession).where(InterviewSession.user_id == user_id,
                                                           col(InterviewSession.ended_at).is_not(None),
                                                           InterviewSession.kind != CLOSED)
                            .order_by(col(InterviewSession.created_at).desc())).all()
    return [PastReport(r.id or 0, r.role or 'Practice', r.kind, r.level, r.question_count, r.overall,
                       _aware(r.created_at)) for r in rows]


def latest_report(user_id: int) -> PastReport | None:
    reports = past_reports(user_id)
    return reports[0] if reports else None


def summary(user_id: int) -> tuple[int, float | None]:
    """Finished interviews and the average overall score across them."""
    scores = [r.overall for r in past_reports(user_id) if r.overall is not None]
    return len(past_reports(user_id)), (round(sum(scores) / len(scores), 1) if scores else None)


def average_score(user_id: int) -> float | None:
    """The average score of every answer given, out of 5. Used by the Readiness Index."""
    exclude = _EXCLUDE.get()
    with session_scope() as session:
        query = select(InterviewAnswer.overall).where(InterviewAnswer.user_id == user_id,
                                                      col(InterviewAnswer.skipped).is_(False))
        if exclude is not None:
            query = query.where(InterviewAnswer.session_id != exclude)
        rows = session.exec(query).all()
    return round(sum(rows) / len(rows), 1) if rows else None


def reported_questions() -> list[tuple[str, int]]:
    """Questions people reported, with how often, most reported first. Holds no names."""
    counts: dict[str, int] = {}
    with session_scope() as session:
        rows = session.exec(select(InterviewAnswer.position, InterviewSession.questions)
                            .join(InterviewSession, col(InterviewSession.id) == col(InterviewAnswer.session_id))
                            .where(col(InterviewAnswer.reported).is_(True))).all()
    for position, questions in rows:
        if 0 <= position < len(questions):
            text = ' '.join(str(questions[position].get('text', '')).split())
            if text:
                counts[text] = counts.get(text, 0) + 1
    return sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))


@dataclass(frozen=True, slots=True)
class BankStats:
    behavioural: int
    general_technical: int
    career_specific: int
    per_skill: list[tuple[str, str, int]]
    """(skill key, label, questions), by label."""
    uncovered: list[str]
    """Essential skills of computing careers that have no technical questions yet."""

    @property
    def technical(self) -> int:
        return sum(n for _, _, n in self.per_skill)

    @property
    def total(self) -> int:
        return self.behavioural + self.general_technical + self.career_specific + self.technical


def bank_stats() -> BankStats:
    catalog = get_catalog()
    skills = _skill_bank()['skills']
    per_skill = sorted(((key, catalog.skill_label(key), len(items)) for key, items in skills.items()),
                       key=lambda row: row[1].lower())
    needed = {s.key for occ in catalog.occupations.values() if occ.field in COMPUTING_FIELDS
              for s in occ.skills if s.essential}
    return BankStats(len(_bank()['general']), len(_skill_bank()['general']),
                     sum(len(v) for v in _bank()['careers'].values()), per_skill,
                     sorted(catalog.skill_label(k) for k in needed if len(skills.get(k, [])) < 2))


# Version 1 practice sessions (kept for older data and callers)


@dataclass(frozen=True, slots=True)
class SessionView:
    id: int
    occupation_key: str
    questions: list[Question]
    answers: dict[int, tuple[str, Feedback]]
    ended: bool

    @property
    def answered(self) -> int:
        return len(self.answers)


def questions_for(occupation_key: str) -> list[Question]:
    """Two behavioural questions, two for the career and one on motivation."""
    occupation = get_catalog().occupations.get(occupation_key)
    title = occupation.title if occupation else ''
    general = {item['key']: item for item in _bank()['general']}
    specific = [_general(q, title) for q in _bank()['careers'].get(occupation_key, [])][:2]
    if len(specific) < 2 and occupation is not None:
        for req in [s for s in occupation.skills if s.essential][: 2 - len(specific)]:
            specific.append(Question(
                f'skill-{req.key}', 'Technical', f'Using {req.label}',
                f'Tell me about a time you used {req.phrase}. What did you do, and what was the result?',
                (req.label.lower(), 'result', 'used', 'problem'),
                f'Describe one real task where you used {req.phrase}: what the problem was, what you did step by step, '
                'and what changed because of it, with a number if you have one.', req.label))
    chosen = [_general(general['proud-project']), _general(general['found-mistake']), *specific,
              _general(general['why-career'], title)]
    return chosen[:5]


def _to_view(row: InterviewSession, rows: list[InterviewAnswer]) -> SessionView:
    questions = [Question.from_dict(q) for q in row.questions]
    answers = {r.position: (r.answer, _answer_view(r).feedback or Feedback({}, 0.0, [], 0)) for r in rows}
    assert row.id is not None
    return SessionView(row.id, row.occupation_key, questions, answers, row.ended_at is not None)


def current_session(user_id: int, occupation_key: str) -> SessionView:
    """The open Version 1 practice session for this career, or a new one."""
    with session_scope() as session:
        row = session.exec(select(InterviewSession).where(InterviewSession.user_id == user_id,
                                                          InterviewSession.occupation_key == occupation_key,
                                                          col(InterviewSession.kind).not_in(list(KINDS)),
                                                          col(InterviewSession.ended_at).is_(None))
                           .order_by(col(InterviewSession.created_at).desc())).first()
        if row is None:
            questions = [Question(q.key, q.kind, q.short, q.text, q.keywords, q.example, q.skill, n)
                         for n, q in enumerate(questions_for(occupation_key), start=1)]
            title = get_catalog().occupations[occupation_key].title if occupation_key in get_catalog().occupations \
                else ''
            row = InterviewSession(user_id=user_id, occupation_key=occupation_key, role=title,
                                   question_count=len(questions), questions=[q.to_dict() for q in questions])
            session.add(row)
            session.flush()
            session.refresh(row)
        answers = session.exec(select(InterviewAnswer).where(InterviewAnswer.session_id == row.id)).all()
        return _to_view(row, list(answers))


def submit(user_id: int, session_id: int, position: int, answer: str) -> Feedback:
    with session_scope() as session:
        row = session.get(InterviewSession, session_id)
        if row is None or row.user_id != user_id:
            raise ValueError('unknown session')
        questions = [Question.from_dict(q) for q in row.questions]
        if not 0 <= position < len(questions):
            raise ValueError('unknown question')
        key = row.occupation_key
    feedback = score_answer(questions[position], answer, [label for _, label in career_skills(key)])
    _save_answer(user_id, session_id, position, answer, feedback)
    return feedback


def end_session(user_id: int, session_id: int) -> None:
    with session_scope() as session:
        row = session.get(InterviewSession, session_id)
        if row is None or row.user_id != user_id:
            return
        scores = session.exec(select(InterviewAnswer.overall).where(InterviewAnswer.session_id == session_id,
                                                                    col(InterviewAnswer.skipped).is_(False))).all()
        row.ended_at = utcnow()
        row.overall = round(sum(scores) / len(scores), 1) if scores else None
        session.add(row)


# Demo and export

DEMO_HR = (
    ('walk-through',
     'I am in the final year of a BS in Computer Science at the University of Southern Punjab in Multan. I became '
     'interested in AI after a machine learning course, and since then I have built small projects in Python. Last '
     'summer I did an internship at a software house where I cleaned customer data. My final-year project is a '
     'question-answering assistant for our university that uses a large language model. I applied because this '
     'role matches what I enjoy and want to get better at.',
     None),
    ('teamwork-conflict',
     'During our software engineering project a teammate wanted to add a chat feature just before the deadline, '
     'while I wanted to finish testing the features we already had. We talked it through in our weekly meeting and '
     'listed what each option would cost us in time. In the end we agreed to submit the tested version and keep chat '
     'as an idea for later.',
     'I wrote the list of remaining test cases, about thirty of them, and showed that finishing them would take most '
     'of the two weeks. That made the decision easy, and in the demo none of the tested features failed.'),
    ('found-mistake',
     'In my internship I noticed that the monthly sales totals in a dashboard looked higher than the figures from '
     'the finance team. I checked the data and found that a CSV file had been imported twice. I removed the '
     'duplicate rows and told my supervisor what had happened.',
     None),
    ('learn-fast',
     'When our final-year project needed a vector database, none of us had used one. I had about a week, so I '
     'followed the official getting-started guide each evening, built a tiny example with fifty of our documents and '
     'compared two embedding models on ten test questions. By the end of the week I had replaced our keyword search, '
     'and correct answers in our test set rose from six to eight out of ten.',
     None),
    ('why-career',
     'I want to work as an AI engineer because I find this area very interesting and it is growing fast. I like '
     'solving problems and learning new things, and I think this role would let me use what I have studied at '
     'university while I keep learning from an experienced team.',
     None),
)
DEMO_TECH = (
    ('proud-project',
     'My final-year project is a question-answering assistant for our university that works in English and Urdu. I '
     'built the retrieval part: I split about 300 university documents into chunks, created embeddings and stored '
     'them in a vector database, then used a large language model to answer from the retrieved text. First we tested '
     'it with 40 real student questions, then I improved the chunking, and as a result correct answers rose from 62 '
     'to 81 percent. I learned that measuring early saves a lot of guessing.',
     None),
    ('python-3',
     'A generator is a function that uses yield to return values one at a time instead of building a whole list. '
     'It is lazy, so it only produces the next item when you iterate, which saves memory. For example, in my project '
     'I read a large log file line by line with a generator instead of loading all of it into memory at once.',
     None),
    ('machine-learning-1',
     'Overfitting is when a model memorises the training data, so it scores well in training but badly on new '
     'data. I check it by comparing the training accuracy with the test accuracy. If the test accuracy is much '
     'lower, the model is overfitting, and I would try a simpler model or get more data.',
     None),
    ('llm-2',
     'Language models predict likely next words, so they can produce confident text that is not true. To reduce '
     'hallucinations I ground the model in retrieved documents, ask it to cite its sources and to say when it does '
     'not know, and lower the temperature.',
     'For example, in my university assistant I added an instruction to answer only from the retrieved passages and '
     'to show the source. On our 40-question test set, made-up answers dropped from 9 to 2.'),
    ('rest-api-2',
     'For a successful read I return 200 OK, and 201 Created when a new resource is created. For invalid input I '
     'return 400 Bad Request with a clear message, 404 Not Found when the resource does not exist, and 500 Internal '
     'Server Error for unexpected failures. I would also use 401 and 403 for authentication and permission problems.',
     None),
    ('rag-3',
     'I would first improve the prompt and try a stronger model, and maybe increase the number of chunks that are '
     'retrieved for each question.',
     'When we tested our assistant, one question about fees failed because the fee table was split across two '
     'chunks, so I made the chunks larger and the answer became correct.'),
    ('mlops-2',
     'Model drift means the model slowly gets worse after deployment because the data changes. I would check its '
     'accuracy every month and retrain it if the accuracy falls.',
     'In our assistant I would monitor the topics of questions each week. If a new topic, such as a change in fees, '
     'suddenly made up a large share, I would add the new documents and re-index them.'),
    ('docker-2',
     'I would use a slim Python base image instead of the full one, and copy the requirements file before the code '
     'so Docker can cache the pip install layer.',
     'For my final-year project the image went from about 1.1 GB to 380 MB after I switched to python:3.12-slim, and '
     'rebuilds after a code change now take seconds because the dependencies layer is cached.'),
)


def _seed_session(user_id: int, kind: str, role: str, occupation_key: str, items: tuple[tuple[str, str, str | None],
                  ...], created_at: datetime) -> None:
    bank = {q.key: q for q in all_bank_questions()}
    general = {item['key']: item for item in _bank()['general']}
    questions = [_general(general['why-career'], role) if key == 'why-career' else bank[key] for key, _, _ in items]
    session_id = _create(user_id, role, kind, 'entry', questions, 'rules', '', occupation_key, created_at)
    skills = [label for _, label in career_skills(occupation_key)]
    room = _load(user_id, session_id)
    order: list[int] = []
    for position, (_, answer, follow_answer) in enumerate(items):
        question = room.questions[position]
        _save_answer(user_id, session_id, position, answer, score_answer(question, answer, skills))
        order.append(position)
        rule = rule_follow_up(question, answer)
        if rule and follow_answer:
            follow = _rule_question(rule, position, question)
            with session_scope() as session:
                row = session.get(InterviewSession, session_id)
                assert row is not None
                row.questions = [*row.questions, follow.to_dict()]
                follow_position = len(row.questions) - 1
                session.add(row)
            _save_answer(user_id, session_id, follow_position, follow_answer,
                         score_answer(follow, follow_answer, skills))
            order.append(follow_position)
    with session_scope() as session:
        for answer_row in session.exec(select(InterviewAnswer).where(InterviewAnswer.session_id == session_id)).all():
            answer_row.created_at = created_at + timedelta(minutes=2 * (order.index(answer_row.position) + 1))
            session.add(answer_row)
    finish(user_id, session_id)
    with session_scope() as session:
        row = session.get(InterviewSession, session_id)
        assert row is not None
        row.ended_at = created_at + timedelta(minutes=4 + 2 * len(items))
        session.add(row)


def seed_demo(user_id: int) -> None:
    """Two finished practice interviews for the demo student, Muaz: HR and behavioural, then technical."""
    _seed_session(user_id, 'hr', 'AI Engineer', 'ai-engineer', DEMO_HR, datetime(2026, 9, 14, 10, 30, tzinfo=UTC))
    _seed_session(user_id, 'technical', 'AI Engineer', 'ai-engineer', DEMO_TECH,
                  datetime(2026, 9, 19, 11, 15, tzinfo=UTC))


def _iso(value: datetime | None) -> str | None:
    return _aware(value).astimezone(UTC).strftime('%Y-%m-%dT%H:%M:%SZ') if value else None


WRITERS = {'ai': 'AI', 'rules': 'Rukh rules', 'bank': 'Rukh question bank'}


def export(user_id: int) -> dict[str, Any]:
    """Every interview with its questions, answers and scores."""
    with session_scope() as session:
        rows = session.exec(select(InterviewSession).where(InterviewSession.user_id == user_id)
                            .order_by(col(InterviewSession.created_at))).all()
    sessions = []
    for row in rows:
        assert row.id is not None
        room = _load(user_id, row.id)
        questions = []
        for position in _order(room):
            question = room.questions[position]
            answer = room.answers.get(position)
            questions.append({
                'number': question.number or None, 'follow_up': question.follow_up, 'kind': question.kind,
                'question': question.text, 'written_by': WRITERS.get(question.source, 'Rukh question bank'),
                'answer': answer.answer if answer else None, 'skipped': bool(answer and answer.skipped),
                'reported': bool(answer and answer.reported),
                'overall': answer.overall if answer and not answer.skipped else None,
                'scores': dict(answer.feedback.scores) if answer and answer.feedback else {},
                'tips': list(answer.feedback.tips) if answer and answer.feedback else [],
            })
        sessions.append({'role': row.role, 'type': KINDS.get(row.kind, 'Practice'),
                         'level': LEVELS.get(row.level, row.level), 'questions_asked': row.question_count,
                         'started': _iso(row.created_at), 'ended': _iso(row.ended_at), 'overall': row.overall,
                         'questions': questions})
    return {'interviews': sessions}
