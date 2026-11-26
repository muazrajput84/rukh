"""LinkedIn profile check: five fixed rules, worth 20 points each, applied to text the person pastes in.

Rukh is not affiliated with LinkedIn. It never logs in to LinkedIn, reads a profile page or posts anything; the person
copies any changes across themselves. Like the ATS Check, the score is practice feedback and can be wrong.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from typing import Any

from sqlmodel import select

from rukh.db.engine import session_scope
from rukh.db.models import LinkedInCheck, User, utcnow
from rukh.domain.text import clean_label, join_names, normalise
from rukh.services import documents, profiles
from rukh.services import resume as resume_service
from rukh.services.catalog import get_catalog
from rukh.services.redact import CNIC, EMAIL, PHONE, PK_MOBILE

FIELDS = ('headline', 'about', 'experience', 'skills')
FIELD_LIMITS = {'headline': 220, 'about': 2600, 'experience': 8000, 'skills': 1500}
TOTAL = 5
POINTS = 20
KEYWORDS = 10
ABOUT_GOOD_WORDS = 80
ABOUT_SHORT_WORDS = 40

ROLE_WORDS = frozenset((
    'engineer', 'developer', 'analyst', 'scientist', 'designer', 'programmer', 'architect', 'consultant', 'specialist',
    'manager', 'researcher', 'administrator', 'accountant', 'teacher', 'lecturer', 'writer', 'marketer', 'officer',
    'technician', 'intern', 'trainee', 'associate', 'executive', 'coordinator', 'auditor', 'editor', 'strategist',
    'tester', 'statistician', 'economist', 'pharmacist', 'nurse', 'doctor', 'lawyer', 'banker', 'freelancer',
    'founder', 'animator', 'photographer', 'translator', 'technologist', 'instructor', 'tutor', 'annotator',
))
STUDENT_WORDS = frozenset((
    'student', 'undergraduate', 'graduate', 'university', 'college', 'institute', 'school', 'studying', 'bs', 'bsc',
    'bscs', 'ms', 'mphil', 'semester', 'final', 'fresher', 'learner', 'campus',
))
CLICHES = ('passionate', 'hardworking', 'hard-working', 'hard working', 'self-motivated', 'highly motivated',
           'motivated', 'dedicated', 'enthusiastic', 'team player', 'go-getter', 'detail-oriented', 'results-driven',
           'self-starter', 'dynamic', 'learn and grow', 'quick learner', 'fast learner', 'think outside the box',
           'guru', 'ninja', 'rockstar', 'synergy')
ACTION_VERBS = frozenset((
    'achieved', 'analysed', 'analyse', 'analyzed', 'analyze', 'automated', 'automate', 'build', 'built', 'cleaned',
    'coordinated', 'created', 'create', 'cut', 'debugged', 'delivered', 'deliver', 'deployed', 'deploy', 'design',
    'designed', 'develop', 'developed', 'documented', 'evaluated', 'evaluate', 'fine-tuned', 'fine-tune', 'improved',
    'improve', 'increased', 'implemented', 'implement', 'integrated', 'labelled', 'labeled', 'launched', 'lead', 'led',
    'maintained', 'maintain', 'managed', 'manage', 'mentored', 'migrated', 'modelled', 'modeled', 'optimised',
    'optimized', 'organised', 'organized', 'prepared', 'presented', 'published', 'raised', 'reduced', 'reduce',
    'refactored', 'researched', 'resolved', 'saved', 'scraped', 'shipped', 'supported', 'taught', 'tested', 'test',
    'trained', 'train', 'visualised', 'visualized', 'won', 'wrote', 'write',
))
MONTHS = {'jan': 1, 'feb': 2, 'mar': 3, 'apr': 4, 'may': 5, 'jun': 6, 'jul': 7, 'aug': 8, 'sep': 9, 'oct': 10,
          'nov': 11, 'dec': 12}
MONTH_NAMES = {v: k.title() for k, v in MONTHS.items()}
MONTH_YEAR = re.compile(r'\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?,?\s+((?:19|20)\d{2})(?!\d)',
                        re.IGNORECASE)
YEAR = re.compile(r'(?<!\d)((?:19|20)\d{2})(?!\d)')
NUMBER_WORDS = {1: 'one', 2: 'two', 3: 'three', 4: 'four', 5: 'five'}


class LinkedInError(ValueError):
    """A message that can be shown to the person as it is."""


@dataclass(frozen=True, slots=True)
class Rule:
    key: str
    title: str
    points: int
    text: str
    tone: str
    """ok, note (passed with a note), info (small fix) or warn (fix first)."""
    suggest: str = ''

    @property
    def passed(self) -> bool:
        return self.points >= POINTS


@dataclass(frozen=True, slots=True)
class Keyword:
    key: str
    label: str
    found: bool


@dataclass(frozen=True, slots=True)
class Check:
    score: int
    passed: int
    total: int
    issues: list[str]
    occupation_key: str
    career: str
    fields: dict[str, str]
    rules: list[Rule]
    keywords: list[Keyword]
    checked_at: datetime | None = None

    @property
    def found(self) -> int:
        return sum(1 for k in self.keywords if k.found)

    @property
    def summary(self) -> str:
        warn = sum(1 for r in self.rules if not r.passed and r.tone == 'warn')
        if self.passed == self.total:
            return 'Your profile passes all 5 rules. Check again after you change your resume or apply for a new role.'
        if warn:
            items = f'the {NUMBER_WORDS.get(warn, str(warn))} orange item{"s" if warn != 1 else ""}'
            verb = 'it matters' if warn == 1 else 'they matter'
            return f'From 5 rules, like the ATS Check. Fix {items} first; {verb} most to recruiters.'
        return 'From 5 rules, like the ATS Check. The blue items are small fixes that make your profile clearer.'


def _tone(points: int) -> str:
    if points >= POINTS:
        return 'ok'
    return 'warn' if points <= 10 else 'info'


def _quote_list(words: list[str]) -> str:
    return join_names([f'“{w[:1].upper() + w[1:]}”' for w in words], 3)


# Shared text helpers


def word_count(text: str) -> int:
    return len(re.findall(r"[^\W\d_][\w'’-]*|\d[\d,.%]*", text or ''))


def _without_contacts(text: str) -> str:
    value = CNIC.sub(' ', text or '')
    value = EMAIL.sub(' ', value)
    value = PK_MOBILE.sub(' ', value)
    return PHONE.sub(' ', value)


def _without_dates(text: str) -> str:
    return YEAR.sub(' ', MONTH_YEAR.sub(' ', text))


def has_number(text: str) -> bool:
    """A figure such as 40%, 1,200 or 12, not counting years, dates or contact details."""
    return re.search(r'\d', _without_dates(_without_contacts(text))) is not None


def short_label(label: str) -> str:
    """'Large language models (LLMs)' -> 'LLMs'. Other labels stay as they are."""
    match = re.search(r'\(([^()]{2,24})\)\s*$', label)
    return match.group(1) if match else label


def short_institution(name: str) -> str:
    """'University of Southern Punjab, Multan' -> 'USP Multan'. Short names are kept."""
    main, _, rest = (name or '').partition(',')
    main = main.strip()
    city = rest.strip().split(',')[0].strip()
    capitals = [w for w in main.split() if w[:1].isupper()]
    short = ''.join(w[0] for w in capitals) if len(capitals) >= 3 and len(main) > 24 else main
    if city and city.lower() not in short.lower():
        return f'{short} {city}'.strip()
    return short


# The five rules


def _role_titles() -> list[str]:
    return [normalise(o.title) for o in get_catalog().occupation_list()]


def _contains(phrase: str, text: str) -> bool:
    return bool(phrase) and re.search(rf'(?<![\w+#]){re.escape(phrase)}(?![\w+#])', text) is not None


def rule_headline(headline: str, career: str, suggestion: str = '') -> Rule:
    """1. The headline names the job the person wants, not only that they are a student or where they study."""
    text = normalise(headline)
    if not text:
        return Rule('headline', 'Add a headline', 0, 'Your headline is the first thing recruiters read in search '
                    'results. Name the role you want and two or three skills.', 'warn', suggestion)
    words = set(text.split())
    target = normalise(career)
    if target and _contains(target, text):
        return Rule('headline', 'Headline names the job you want', POINTS,
                    f'It says {career}, so recruiters who search for the role can find you.', 'ok')
    if words & ROLE_WORDS or any(_contains(title, text) for title in _role_titles()):
        return Rule('headline', 'Headline names a different role', 15,
                    f'It names a role, but not {career}, the role you are checking for. Use the title recruiters '
                    'search for.', 'info', suggestion)
    if words & STUDENT_WORDS:
        return Rule('headline', 'Headline is too general', 5, 'Recruiters search by role and skill. Say what you want '
                    'to do, not only where you study.', 'warn', suggestion)
    return Rule('headline', 'Headline does not name a job', 10, 'Recruiters search by role and skill. Start with the '
                'job you want, then add two or three skills.', 'warn', suggestion)


def rule_contact(about: str) -> Rule:
    """2. No phone number, personal email or identity number in the About section, which anyone can read."""
    value = about or ''
    has_id = CNIC.search(value) is not None
    value = CNIC.sub(' ', value)
    has_email = EMAIL.search(value) is not None
    value = EMAIL.sub(' ', value)
    has_phone = PK_MOBILE.search(value) is not None or PHONE.search(value) is not None
    if has_id:
        return Rule('contact', 'ID number in your About section', 0, 'Remove your CNIC number now. Identity numbers '
                    'should never be on a public profile.', 'warn')
    points = POINTS - (10 if has_phone else 0) - (10 if has_email else 0)
    if has_phone and has_email:
        return Rule('contact', 'Contact details in your About section', points, 'Your profile is public. Keep your '
                    'phone number and personal email off it; recruiters can message you on LinkedIn instead.', 'warn')
    if has_phone:
        return Rule('contact', 'Phone number in your About section', points, 'Your profile is public. Keep your '
                    'phone number off it; recruiters can message you on LinkedIn instead.', 'warn')
    if has_email:
        return Rule('contact', 'Email address in your About section', points, 'Your profile is public. Keep your '
                    'personal email off it; recruiters can message you on LinkedIn instead.', 'warn')
    return Rule('contact', 'No contact details in About', POINTS, 'Your About section has no phone number or email, '
                'so your public profile keeps them private.', 'ok')


def cliches(text: str) -> list[str]:
    lowered = ' '.join((text or '').lower().split())
    found: list[str] = []
    for phrase in CLICHES:
        if re.search(rf'\b{re.escape(phrase)}\b', lowered) and not any(phrase in f for f in found):
            found.append(phrase)
    return found


def rule_about(about: str) -> Rule:
    """3. The About section is long and specific enough: enough words, a number or named tools, and no cliches."""
    clean = _without_contacts(about)
    words = word_count(clean)
    if words == 0:
        return Rule('about', 'Add an About section', 0, 'Write 80 to 300 words: the work you want, one project with '
                    'a result, and the tools you use.', 'warn')
    points = POINTS
    short = words < ABOUT_GOOD_WORDS
    if words < ABOUT_SHORT_WORDS:
        points -= 10
    elif short:
        points -= 5
    number = has_number(clean)
    tools = len(documents.find_skills(clean, get_catalog().index.names())) >= 2
    if not number and not tools:
        points -= 6
    elif not number or not tools:
        points -= 3
    found = cliches(clean)
    points -= min(6, 2 * len(found))
    points = max(0, points)
    if points >= POINTS:
        return Rule('about', 'About section is specific', POINTS, f'{words} words that name your tools and include '
                    'a real number, so recruiters can see what you have done.', 'ok')
    generic = bool(found) or not number or not tools
    title = ('About section is short and generic' if short and generic else
             'About section is too short' if short else 'About section is too generic')
    parts: list[str] = []
    if short:
        parts.append(f'{words} words. Aim for 80 to 300: the work you want, one project with a result, and the tools '
                     'you use.')
    if found:
        parts.append(f'{_quote_list(found)} say{"s" if len(found) == 1 else ""} little; a real result says more.')
    if not number:
        parts.append('Add one number, such as users, accuracy or hours saved.')
    if not tools:
        parts.append('Name the tools you used, for example Python or SQL.')
    return Rule('about', title, points, ' '.join(parts), _tone(points))


def _dates(text: str) -> tuple[set[int], set[tuple[int, int]]]:
    months = {(MONTHS[m.group(1).lower()[:3]], int(m.group(2))) for m in MONTH_YEAR.finditer(text or '')}
    years = {int(y) for y in YEAR.findall(text or '')}
    return years, months


def _years_text(years: set[int]) -> str:
    return join_names([str(y) for y in sorted(years)], 4)


def _months_text(months: set[tuple[int, int]]) -> str:
    return join_names([f'{MONTH_NAMES[m]} {y}' for m, y in sorted(months, key=lambda x: (x[1], x[0]))], 4)


def resume_dates(resume: dict[str, Any] | None) -> str:
    """The start and end of each role on the resume, as one string."""
    items = (resume or {}).get('experience') or []
    return ' ; '.join(f'{item.get("start", "")} {item.get("end", "")}' for item in items)


def rule_dates(experience: str, resume: dict[str, Any] | None) -> Rule:
    """4. Dates in Experience match the resume. With no dated experience on the resume, it passes with a note."""
    r_years, r_months = _dates(resume_dates(resume))
    if not r_years:
        return Rule('dates', 'Dates could not be compared', POINTS, 'Your Rukh resume has no experience dates yet, so '
                    'Rukh could not compare them. Add your roles to the resume, then check again.', 'note')
    l_years, l_months = _dates(experience)
    if not l_years:
        return Rule('dates', 'Experience has no dates', 10, 'Your resume dates your experience '
                    f'{_years_text(r_years)}. Add the same months and years to each role on your profile.', 'warn')
    if not r_years <= l_years:
        return Rule('dates', 'Dates differ from your resume', 5, f'Your resume says {_years_text(r_years)}; your '
                    f'profile says {_years_text(l_years)}. Recruiters notice when they do not match.', 'warn')
    if r_months and not r_months <= l_months:
        if not l_months:
            return Rule('dates', 'Add months to your dates', 15, f'Your resume gives months, such as '
                        f'{_months_text(set(sorted(r_months)[:1]))}. Show them on your profile too.', 'info')
        return Rule('dates', 'Dates differ from your resume', 15, f'Your resume says {_months_text(r_months)}; your '
                    f'profile says {_months_text(l_months)}. Use the same months in both.', 'info')
    return Rule('dates', 'Dates match your resume', POINTS, f'The dates in your experience match your resume '
                f'({_years_text(r_years)}).', 'ok')


def action_verbs(text: str) -> list[str]:
    found: list[str] = []
    for word in re.findall(r"[a-z][a-z'-]*", (text or '').lower()):
        if word in ACTION_VERBS and word not in found:
            found.append(word)
    return found


def rule_work(experience: str) -> Rule:
    """5. Experience shows real work: action verbs and numbers."""
    if word_count(experience) == 0:
        return Rule('work', 'Add your experience', 0, 'Paste your internships, jobs, volunteering or projects. Each '
                    'should say what you did and what changed.', 'warn')
    verbs = action_verbs(experience)
    number = has_number(experience)
    if verbs and number:
        named = join_names([v[:1].upper() + v[1:] for v in verbs[:2]], 2)
        return Rule('work', 'Experience shows real work', POINTS, f'Your roles use action verbs such as {named} and '
                    'include numbers, so recruiters can see the result.', 'ok')
    if verbs:
        return Rule('work', 'Experience needs numbers', 12, 'Add a number to each role: users, rows of data, accuracy '
                    'or time saved.', 'info')
    if number:
        return Rule('work', 'Experience needs action verbs', 12, 'Start each line with an action verb, such as Built, '
                    'Trained or Analysed.', 'info')
    return Rule('work', 'Experience does not show your work', 5, 'Say what you did and what changed. Start with an '
                'action verb and add one number.', 'warn')


# Keywords and the suggested headline


def keywords(text: str, occupation_key: str) -> list[Keyword]:
    """The career's top ten skills, each marked found or missing in the pasted text (names and aliases count)."""
    catalog = get_catalog()
    occupation = catalog.occupations.get(occupation_key)
    if occupation is None:
        return []
    top = occupation.skills[:KEYWORDS]
    found = set(documents.find_skills(text or '', catalog.index.names()))
    norm = normalise(text or '')
    for req in top:
        if req.key in found:
            continue
        entry = catalog.index.get(req.key)
        names = entry.names() if entry else [req.label]
        if any(len(n) >= 3 and _contains(n, norm) for n in (normalise(x) for x in names)):
            found.add(req.key)
    return [Keyword(req.key, req.label, req.key in found) for req in top]


def suggest_headline(user_id: int, occupation_key: str, pasted: str = '') -> str:
    """'Aspiring AI Engineer | Python, Machine learning, LLMs | BS Computer Science, USP Multan', from real facts only:
    the chosen career, skills the person already has that the career needs, and their highest qualification."""
    catalog = get_catalog()
    occupation = catalog.occupations.get(occupation_key)
    if occupation is None:
        return ''
    order = [s.key for s in occupation.skills]
    have = {s.key for s in profiles.list_skills(user_id) if s.key}
    have |= set(documents.find_skills(pasted or '', catalog.index.names()))
    skills = [short_label(catalog.skill_label(k)) for k in order if k in have][:3]
    education = profiles.list_education(user_id)
    degree = ''
    if education:
        best = max(education, key=lambda e: (e.level, e.in_progress, e.end_year or 0, e.start_year or 0))
        place = short_institution(best.institution)
        degree = ', '.join(p for p in (best.title, place) if p)
    parts = [f'Aspiring {occupation.title}']
    if skills:
        parts.append(', '.join(skills))
    if degree:
        parts.append(degree)
    return ' | '.join(parts)[:FIELD_LIMITS['headline']]


# Running and saving a check


def default_career(user_id: int) -> str | None:
    """The person's target career, used as the role to check for until they choose another."""
    with session_scope() as session:
        user = session.get(User, user_id)
        return profiles.target_key(user) if user else None


def clean_fields(headline: str = '', about: str = '', experience: str = '', skills: str = '') -> dict[str, str]:
    values = {'headline': headline, 'about': about, 'experience': experience, 'skills': skills}
    out: dict[str, str] = {}
    for key in FIELDS:
        raw = str(values.get(key) or '').replace('\r\n', '\n').strip()
        if key == 'headline':
            raw = clean_label(raw, FIELD_LIMITS[key])
        out[key] = raw[:FIELD_LIMITS[key]]
    return out


def evaluate(fields: dict[str, str], occupation_key: str, *, resume: dict[str, Any] | None = None,
             suggestion: str = '') -> tuple[list[Rule], list[Keyword]]:
    """The five rules and the keyword list for pasted profile text. Reads nothing from the person's account."""
    catalog = get_catalog()
    occupation = catalog.occupations.get(occupation_key)
    career = occupation.title if occupation else ''
    rules = [rule_headline(fields.get('headline', ''), career, suggestion), rule_contact(fields.get('about', '')),
             rule_about(fields.get('about', '')), rule_dates(fields.get('experience', ''), resume),
             rule_work(fields.get('experience', ''))]
    text = '\n'.join(fields.get(k, '') for k in FIELDS)
    return rules, keywords(text, occupation_key)


def _resume_for(user_id: int) -> dict[str, Any] | None:
    data, _template, saved = resume_service.get(user_id)
    return data if saved else None


def _store(user_id: int, fields: dict[str, str], occupation_key: str, rules: list[Rule],
           found: list[Keyword]) -> Check:
    occupation = get_catalog().occupations.get(occupation_key)
    career = occupation.title if occupation else ''
    # Identity numbers are never kept, even when someone pastes one by mistake.
    stored = {k: CNIC.sub('[ID number removed]', v) for k, v in fields.items()}
    score = sum(r.points for r in rules)
    passed = sum(1 for r in rules if r.passed)
    report = {'rules': [asdict(r) for r in rules], 'keywords': [asdict(k) for k in found], 'career': career}
    with session_scope() as session:
        row = session.exec(select(LinkedInCheck).where(LinkedInCheck.user_id == user_id)).first()
        if row is None:
            row = LinkedInCheck(user_id=user_id)
        row.occupation_key = occupation_key
        row.fields = stored
        row.score = score
        row.passed = passed
        row.report = report
        row.created_at = utcnow()
        session.add(row)
        session.flush()
        return _from_row(row)


def check(user_id: int, *, headline: str = '', about: str = '', experience: str = '', skills: str = '',
          occupation_key: str = '') -> Check:
    """Run the five rules on the pasted text for one career, save the result as the latest check and return it."""
    if occupation_key not in get_catalog().occupations:
        raise LinkedInError('Choose the role you want, so Rukh knows which keywords to look for.')
    fields = clean_fields(headline, about, experience, skills)
    if not any(fields.values()):
        raise LinkedInError('Paste at least your headline and About section first.')
    pasted = '\n'.join(fields[k] for k in FIELDS)
    suggestion = suggest_headline(user_id, occupation_key, pasted)
    rules, found = evaluate(fields, occupation_key, resume=_resume_for(user_id), suggestion=suggestion)
    return _store(user_id, fields, occupation_key, rules, found)


def _from_row(row: LinkedInCheck) -> Check:
    report = row.report or {}
    rules = [Rule(**r) for r in report.get('rules', [])]
    found = [Keyword(**k) for k in report.get('keywords', [])]
    career = report.get('career') or ''
    if not career:
        occupation = get_catalog().occupations.get(row.occupation_key)
        career = occupation.title if occupation else ''
    fields = {k: str((row.fields or {}).get(k, '')) for k in FIELDS}
    checked = row.created_at.replace(tzinfo=UTC) if row.created_at and row.created_at.tzinfo is None else row.created_at
    return Check(score=row.score, passed=row.passed, total=TOTAL, issues=[r.title for r in rules if not r.passed],
                 occupation_key=row.occupation_key, career=career, fields=fields, rules=rules, keywords=found,
                 checked_at=checked)


def latest(user_id: int) -> Check | None:
    """The last saved check, or None before the first one."""
    with session_scope() as session:
        row = session.exec(select(LinkedInCheck).where(LinkedInCheck.user_id == user_id)).first()
        return _from_row(row) if row is not None else None


def clear(user_id: int) -> bool:
    with session_scope() as session:
        row = session.exec(select(LinkedInCheck).where(LinkedInCheck.user_id == user_id)).first()
        if row is None:
            return False
        session.delete(row)
        return True


# Demo and export

DEMO_FIELDS = {
    'headline': 'BS Computer Science student at University of Southern Punjab, Multan',
    'about': (
        'I am a final-year BS Computer Science student at the University of Southern Punjab in Multan, and I want to '
        'work as an AI engineer. I founded Rukh, an AI career guidance platform for students in Pakistan, built in '
        'Python with a skill matching model and a chatbot that answers from a small, checked knowledge base. During a '
        'summer internship I built a retrieval-augmented chatbot over 1,200 pages of company documents using '
        'LangChain, FastAPI and a Chroma vector database, and it cut the time support staff spent searching by about '
        '40%. I '
        'also trained a PyTorch text classifier that reached 91% accuracy on 8,000 labelled support tickets. I like '
        'turning messy data into tools that people use every day, and I am looking for an AI engineering internship '
        'or graduate role from 2027.'
    ),
    'experience': (
        'AI Intern, a software house in Multan · Jun 2026 to Aug 2026\n'
        'Built a retrieval-augmented chatbot over 1,200 pages of internal documents with LangChain, FastAPI and '
        'Chroma. Wrote evaluation scripts for 150 test questions and raised correct answers from 62% to 84%. '
        'Presented the results to an engineering team of 12.\n\n'
        'Teaching Assistant, Programming Fundamentals, University of Southern Punjab · Feb 2026 to May 2026\n'
        'Supported 45 first-year students in weekly Python labs and wrote 10 practice exercises with model answers.'
    ),
    'skills': 'Python, PyTorch, Machine Learning, Deep Learning, LLMs, Prompt Engineering, SQL, Git, REST APIs, '
              'Vector Databases',
}


def seed_demo(user_id: int) -> None:
    """A saved check for AI Engineer that passes four of five rules: the headline names the university, not the job.

    The text is a realistic sample for the demo student Muaz Rajput and contains no contact details.
    """
    occupation_key = 'ai-engineer'
    if occupation_key not in get_catalog().occupations:
        return
    fields = clean_fields(**DEMO_FIELDS)
    pasted = '\n'.join(fields[k] for k in FIELDS)
    suggestion = suggest_headline(user_id, occupation_key, pasted)
    rules, found = evaluate(fields, occupation_key, resume=_resume_for(user_id), suggestion=suggestion)
    _store(user_id, fields, occupation_key, rules, found)


def export(user_id: int) -> dict[str, Any]:
    """The latest LinkedIn check: the pasted text, the role, the score and each rule's result."""
    item = latest(user_id)
    if item is None:
        return {'linkedin_check': None}
    return {'linkedin_check': {
        'career': item.occupation_key, 'fields': dict(item.fields), 'score': item.score, 'passed': item.passed,
        'total': item.total,
        'rules': [{'title': r.title, 'points': r.points, 'passed': r.passed, 'text': r.text,
                   'suggestion': r.suggest} for r in item.rules],
        'keywords': [{'skill': k.label, 'found': k.found} for k in item.keywords],
        'checked_at': item.checked_at.astimezone(UTC).strftime('%Y-%m-%dT%H:%M:%SZ') if item.checked_at else None,
    }}
