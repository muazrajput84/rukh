"""ATS Check: a rule-based estimate of how an applicant tracking system reads a resume for one job post.

Six fixed rules add up to 100. No language model is involved and no employer's own system is used.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import asdict, dataclass, field
from typing import Any

from sqlmodel import col, select

from rukh.db.engine import session_scope
from rukh.db.models import ATSCheck
from rukh.domain.text import clean_label, normalise
from rukh.services import documents, profiles
from rukh.services.catalog import get_catalog
from rukh.services.documents import Block

SHORT_POST_WORDS = 60
STOPWORDS_WORDS = (
    'a about above after all also an and any are as at be been being both but by can could did do does '
    'each for from had has have having he her here his how i if in into is it its just may me more most '
    'must my no nor not of on once only or other our out over own same she should so some such than that '
    'the their them then there these they this those through to too under until up very was we were what '
    'when where which while who whom why will with would you your yours able across work working job role '
    'team teams candidate candidates looking join company experience years year required requirements '
    'preferred plus strong good excellent ability using use including new within per etc will skills '
    'skill knowledge understanding responsibilities responsible duties'
)
STOPWORDS = frozenset(STOPWORDS_WORDS.split())

SECTION_PATTERNS = {
    'summary': r'(summary|profile|objective|about me)',
    'experience': r'(experience|work history|employment|internships?)',
    'projects': r'(projects?|portfolio)',
    'education': r'(education|academic|qualifications?)',
    'skills': r'(skills|technical skills|core skills|competencies|tools)',
}
# Words that often come before a heading, as in Work Experience, Professional Summary or Academic Projects.
HEADING_QUALIFIERS = (r'(?:(?:work|professional|relevant|academic|career|key|personal|technical|core|selected|'
                      r'research|industry|other|additional|university) ){0,2}')
DATE_STYLES = {
    'month_year': re.compile(r'\b(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.? \d{4}\b', re.I),
    'numeric': re.compile(r'\b\d{1,2}/\d{4}\b'),
}


@dataclass(frozen=True, slots=True)
class Part:
    key: str
    label: str
    score: float
    out_of: int


@dataclass(frozen=True, slots=True)
class Fix:
    title: str
    detail: str
    priority: str
    gain: float


@dataclass
class Report:
    score: int
    parts: list[Part]
    matched: list[str]
    missing: list[str]
    missing_in_profile: list[str]
    fixes: list[Fix]
    potential: int
    warnings: list[str] = field(default_factory=list)
    job_title: str = ''

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Report:
        return cls(score=data['score'], parts=[Part(**p) for p in data['parts']], matched=data['matched'],
                   missing=data['missing'], missing_in_profile=data.get('missing_in_profile', []),
                   fixes=[Fix(**f) for f in data['fixes']], potential=data['potential'],
                   warnings=data.get('warnings', []), job_title=data.get('job_title', ''))

    @property
    def headline(self) -> str:
        fixes = len(self.fixes)
        if self.score >= 80:
            return 'Strong match' + (f', with {fixes} small thing{"s" if fixes != 1 else ""} to fix' if fixes else '')
        if self.score >= 60:
            return f'Good match, with {fixes} thing{"s" if fixes != 1 else ""} to fix'
        return f'Weak match, with {fixes} thing{"s" if fixes != 1 else ""} to fix first'


def _words(text: str) -> list[str]:
    return re.findall(r"[a-zA-Z][a-zA-Z+#.\-']*", text)


def job_keywords(job_text: str, limit: int = 14) -> list[str]:
    """Skills from the catalogue named in the post, topped up with its most frequent other words."""
    catalog = get_catalog()
    keys = documents.find_skills(job_text, catalog.index.names())
    keywords = [catalog.skill_label(k) for k in keys]
    if len(keywords) < 8:
        counts = Counter(w.lower().strip('.-') for w in _words(job_text))
        known = {normalise(k) for k in keywords}
        for word, n in counts.most_common(60):
            if len(keywords) >= 8:
                break
            if n < 2 or len(word) < 4 or word in STOPWORDS or normalise(word) in known:
                continue
            keywords.append(word)
    return keywords[:limit]


def _present(keyword: str, text_norm: str, names: dict[str, str]) -> bool:
    """A keyword is present when its name or any alias of the same skill appears in the resume."""
    catalog = get_catalog()
    key = names.get(normalise(keyword))
    candidates = {normalise(keyword)}
    if key is not None:
        entry = catalog.index.get(key)
        if entry:
            candidates |= {normalise(n) for n in entry.names()}
    return any(re.search(rf'(?<![\w+#]){re.escape(c)}(?![\w+#])', text_norm) for c in candidates if c)


def _sections(text: str) -> dict[str, str]:
    """Split resume text into sections by heading lines. Text before the first heading is 'top'."""
    found: dict[str, list[str]] = {'top': []}
    current = 'top'
    for line in text.splitlines():
        stripped = line.strip().strip(':').lower()
        hit = None
        if 0 < len(stripped) <= 40:
            for name, pattern in SECTION_PATTERNS.items():
                if re.fullmatch(rf'{HEADING_QUALIFIERS}{pattern}( (and|&) [a-z ]+)?', stripped):
                    hit = name
                    break
        if hit:
            current = hit
            found.setdefault(current, [])
        else:
            found.setdefault(current, []).append(line)
    return {k: '\n'.join(v) for k, v in found.items()}


def _bullets(text: str) -> list[str]:
    return [line.strip()[1:].strip() for line in text.splitlines() if line.strip()[:1] in {'•', '-', '*', '▪', '–'}]


def analyse(resume_text: str, job_text: str, job_title: str = '', profile_skills: set[str] | None = None) -> Report:
    catalog = get_catalog()
    names = catalog.index.names()
    text_norm = normalise(resume_text)
    sections = _sections(resume_text)
    warnings: list[str] = []
    job_words = len(job_text.split())
    if job_words < SHORT_POST_WORDS:
        warnings.append('This job post is short, so the score is less reliable. Paste the full post if you can.')
    title = clean_label(job_title or next((ln for ln in job_text.splitlines() if ln.strip()), ''), 120)

    keywords = job_keywords(job_text)
    matched = [k for k in keywords if _present(k, text_norm, names)]
    missing = [k for k in keywords if k not in matched]
    keyword_score = 30.0 * len(matched) / len(keywords) if keywords else 15.0

    word_count = len(resume_text.split())
    bullets = _bullets(resume_text)
    format_score = 20.0
    fixes: list[Fix] = []
    if word_count < 250:
        format_score -= 6
        fixes.append(Fix('Add more detail',
                         f'Your resume has about {word_count} words. Aim for 300 to 700 for one page.',
                         'Medium', 6))
    elif word_count > 1000:
        format_score -= 4
        fixes.append(Fix('Shorten your resume', f'About {word_count} words. Keep a graduate resume to one page.',
                         'Low', 4))
    if not bullets:
        format_score -= 4
        fixes.append(Fix('Use bullet points', 'Tracking systems and readers scan bullets more easily than paragraphs.',
                         'Medium', 4))
    styles = {name for name, pattern in DATE_STYLES.items() if pattern.search(resume_text)}
    year_only = re.search(r'\b(19|20)\d{2}\s*(to|-|–)\s*((19|20)\d{2}|present)\b', resume_text, re.I)
    if len(styles) > 1 or (styles and year_only):
        format_score -= 4
        fixes.append(Fix('Use one date style', 'Some dates show months and others only years. Use one style, such as '
                         'Jun 2025, everywhere.', 'Medium', 4))
    if re.search('[\U0001F300-\U0001FAFF☀-➿]', resume_text):
        format_score -= 3
        fixes.append(Fix('Remove symbols and emoji', 'Some tracking systems cannot read them.', 'Low', 3))
    has_email = re.search(r'[\w.+-]+@[\w-]+\.[\w.]+', resume_text) is not None
    has_phone = re.search(r'(\+92|0)3\d{2}[\s-]?\d{7}|\+?\d[\d\s-]{8,}\d', resume_text) is not None
    if not (has_email or has_phone):
        format_score -= 3
        fixes.append(Fix('Add your contact details', 'Put your email and phone number at the top.', 'High', 3))

    section_score = 0.0
    weights = {'summary': 3, 'experience_or_projects': 4, 'education': 4, 'skills': 4}
    present = set(sections)
    if 'summary' in present:
        section_score += weights['summary']
    else:
        fixes.append(Fix('Add a short summary', 'Two or three sentences at the top about who you are and the role '
                         'you want.', 'Medium', 3))
    if 'experience' in present or 'projects' in present:
        section_score += weights['experience_or_projects']
    else:
        fixes.append(Fix('Add experience or projects', 'Show where you used your skills, even in university '
                         'projects.', 'High', 4))
    if 'education' in present:
        section_score += weights['education']
    else:
        fixes.append(Fix('Add an Education section', 'Tracking systems look for it by name.', 'High', 4))
    if 'skills' in present:
        section_score += weights['skills']
    else:
        fixes.append(Fix('Add a Skills section', 'List your tools and skills under a clear Skills heading.', 'High', 4))
    order = [name for name in sections if name != 'top']
    if 'skills' in order and 'experience' in order and order.index('skills') > order.index('experience') + 1:
        fixes.append(Fix('Move Skills higher', 'Readers scan the top of the page first. Place Skills right after your '
                         'Summary.', 'Low', 0))

    evidence = normalise(' '.join(sections.get(k, '') for k in ('experience', 'projects', 'top')))
    used = [k for k in keywords if _present(k, evidence, names)]
    relevance = 15.0 * len(used) / len(keywords) if keywords else 7.5

    title_norm = normalise(title)
    title_words = [w for w in title_norm.split() if w not in STOPWORDS and len(w) > 2 and not w.startswith('(')]
    if title_norm and re.search(re.escape(normalise(re.sub(r'\(.*?\)', '', title))), text_norm):
        title_score = 10.0
    elif title_words and any(w in text_norm for w in title_words[-1:]):
        title_score = 6.0
    else:
        title_score = 0.0
        if title:
            fixes.append(Fix('Mention the job title', f'Use the words "{title}" in your summary if they are true for '
                             'you.', 'Medium', 6))

    with_numbers = [b for b in bullets if re.search(r'\d', b)]
    share = len(with_numbers) / len(bullets) if bullets else 0.0
    results_score = 10.0 * min(1.0, share / 0.5)
    if bullets and share < 0.5:
        lacking = len(bullets) - len(with_numbers)
        fixes.append(Fix('Add numbers to your results', f'{lacking} bullet{"s have" if lacking != 1 else " has"} no '
                         'figures. Say how much data you handled or how much time you saved.', 'High',
                         round(10 - results_score, 1)))

    owned = profile_skills or set()
    in_profile = [k for k in missing if normalise(k) in owned]
    if missing:
        detail = ('Add only the ones you can back up.' + (f' {len(in_profile)} of them are already in your profile.'
                                                          if in_profile else ''))
        fixes.insert(0, Fix(f'Add missing keywords: {", ".join(missing[:3])}{" and more" if len(missing) > 3 else ""}',
                            detail, 'High' if len(missing) > 2 else 'Medium', round(30 - keyword_score, 1)))

    parts = [
        Part('keywords', 'Keyword match', round(keyword_score, 1), 30),
        Part('format', 'Parsing and format', round(max(0.0, format_score), 1), 20),
        Part('sections', 'Sections', round(section_score, 1), 15),
        Part('relevance', 'Experience relevance', round(relevance, 1), 15),
        Part('title', 'Job title match', round(title_score, 1), 10),
        Part('results', 'Measurable results', round(results_score, 1), 10),
    ]
    total = round(sum(p.score for p in parts))
    order_rank = {'High': 0, 'Medium': 1, 'Low': 2}
    fixes.sort(key=lambda f: (order_rank[f.priority], -f.gain))
    potential = min(100, round(total + sum(f.gain for f in fixes[:3]) * 0.8))
    return Report(total, parts, matched, missing, in_profile, fixes[:5], potential, warnings, title)


KEEP_CHECKS = 50


def run_check(user_id: int, resume_text: str, job_text: str, job_title: str = '', source: str = 'builder') -> Report:
    catalog = get_catalog()
    profile_skills = {normalise(catalog.skill_label(s.key)) for s in profiles.list_skills(user_id) if s.key}
    report = analyse(resume_text, job_text, job_title, profile_skills)
    with session_scope() as session:
        session.add(ATSCheck(user_id=user_id, job_title=report.job_title[:160], job_text=job_text[:20_000],
                             resume_source=source, score=report.score, report=report.to_dict()))
        session.flush()
        # Keep the most recent checks only, so the database cannot grow without limit.
        newest_first = (col(ATSCheck.created_at).desc(), col(ATSCheck.id).desc())
        old = session.exec(select(ATSCheck).where(ATSCheck.user_id == user_id)
                           .order_by(*newest_first).offset(KEEP_CHECKS)).all()
        for row in old:
            session.delete(row)
    return report


def latest(user_id: int) -> tuple[Report, str, str] | None:
    with session_scope() as session:
        row = session.exec(select(ATSCheck).where(ATSCheck.user_id == user_id)
                           .order_by(col(ATSCheck.created_at).desc())).first()
        if row is None:
            return None
        return Report.from_dict(row.report), row.job_text, row.job_title


def report_blocks(report: Report) -> list[Block]:
    out = [Block('title', 'ATS Check Report'),
           Block('subtitle', f'{report.job_title} · score {report.score} out of 100 · estimate by Rukh'),
           Block('heading', 'Scores')]
    out += [Block('row', p.label, f'{p.score:g} of {p.out_of}') for p in report.parts]
    out.append(Block('heading', 'Keywords'))
    out.append(Block('para', 'Found: ' + (', '.join(report.matched) or 'none')))
    out.append(Block('para', 'Missing: ' + (', '.join(report.missing) or 'none')))
    out.append(Block('heading', 'Fix These First'))
    out += [Block('bullet', f'{f.title} ({f.priority}). {f.detail}') for f in report.fixes]
    out += [Block('space'), Block('small', 'Scores follow six fixed rules. No employer\'s own ATS is used, so treat '
                                           'the score as a guide.')]
    return out
