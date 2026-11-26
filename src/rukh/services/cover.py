"""Cover letters drafted only from facts in the resume. Gaps that only the person can fill are left in brackets."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from sqlmodel import col, select

from rukh.db.engine import session_scope
from rukh.db.models import CoverLetter
from rukh.domain.text import clean_label, join_names, normalise
from rukh.services import ats, documents
from rukh.services import resume as resume_service
from rukh.services.documents import Block

TONES = {'formal': 'Formal', 'friendly': 'Friendly', 'confident': 'Confident'}
LENGTHS = {'short': 'Short, about 100 words', 'standard': 'Standard, about 150 words'}
WHY_GAP = '[One sentence on why this company]'
GAP = re.compile(r'\[[^\]]+\]')


@dataclass(frozen=True, slots=True)
class Draft:
    text: str
    words: int
    gaps: int


def _as_clause(bullet: str) -> str:
    """'Cleaned and merged sales files' -> 'cleaned and merged sales files'."""
    value = bullet.strip().rstrip('.')
    value = re.sub(r',?\s*\[result with a number\]', '', value)
    if len(value) > 1 and value[0].isupper() and value[1].islower():
        value = value[0].lower() + value[1:]
    return value


def _lower_title(title: str) -> str:
    """'Teaching Assistant' -> 'teaching assistant' and 'AI Intern' -> 'AI intern', for use inside a sentence."""
    return ' '.join(w.lower() if w[:1].isupper() and w[1:].islower() else w for w in title.split())


def _institution(name: str) -> str:
    """'University of Southern Punjab' reads better as 'the University of Southern Punjab' in a sentence."""
    first = name.split()[0].lower() if name.split() else ''
    return f'the {name}' if first in ('university', 'institute', 'college') else name


def _evidence(data: dict[str, Any], keywords: list[str], limit: int) -> list[tuple[str, str]]:
    """Up to ``limit`` resume bullets with their context, preferring ones that mention job keywords."""
    from rukh.services.catalog import get_catalog

    items: list[tuple[int, str, str]] = []
    wanted = [normalise(k) for k in keywords]
    names = get_catalog().index.names()
    wanted_skills = set(documents.find_skills(' '.join(keywords), names)) if keywords else set()

    def score(bullet: str) -> int:
        """Keywords and catalogue skills the bullet shares with the job post, with aliases such as LangChain."""
        plain = sum(1 for w in wanted if w and w in normalise(bullet))
        return plain + len(wanted_skills & set(documents.find_skills(bullet, names)))

    for exp in data.get('experience', []):
        role = (exp.get('role') or '').split(',')[0].strip()
        org = exp.get('org') or ''
        if role:
            article = 'an' if role[:1].lower() in 'aeiou' else 'a'
            org_text = f' at {org}' if org and not org.lower().startswith(('a ', 'an ', 'the ')) else \
                (f' in {org[:1].lower() + org[1:]}' if org else '')
            if org_text.startswith(' at '):
                org_text = f' at {_institution(org)}'
            context = f'as {article} {_lower_title(role)}{org_text}'
        else:
            context = 'in my work experience'
        for bullet in exp.get('bullets', []):
            items.append((score(bullet) + 1, context, bullet))
    for project in data.get('projects', []):
        context = f'in my project {project["name"]}' if project.get('name') else 'in a university project'
        for bullet in project.get('bullets', []):
            items.append((score(bullet), context, bullet))
    items.sort(key=lambda item: -item[0])
    return [(context, bullet) for _, context, bullet in items[:limit]]


def draft(data: dict[str, Any], *, job_title: str, company: str = '', tone: str = 'formal', length: str = 'short',
          job_text: str = '') -> Draft:
    title = clean_label(job_title, 120) or '[Job title]'
    firm = clean_label(company, 120) or '[Company]'
    name = data.get('contact', {}).get('name') or '[Your name]'
    keywords = ats.job_keywords(job_text) if job_text else []
    skills = data.get('skills', [])
    matched = [s for s in skills if normalise(s) in {normalise(k) for k in keywords}] or skills[:3]
    education = data.get('education', [])
    study = ''
    if education:
        first = education[0]
        end = (first.get('end') or '').lower()
        if end == 'present':
            place = f' at {_institution(first["institution"])}' if first.get('institution') else ''
            study = f'I am completing my {first["title"]}{place}'
        elif end:
            place = f' from {_institution(first["institution"])}' if first.get('institution') else ''
            study = f'I hold a {first["title"]}{place}'
        else:
            place = f' at {_institution(first["institution"])}' if first.get('institution') else ''
            study = f'I studied {first["title"]}{place}'

    greeting = f'Dear {firm} team,' if tone == 'friendly' and not firm.startswith('[') else 'Dear Hiring Manager,'
    if tone == 'friendly':
        opening = f'I was glad to see your opening for a {title} at {firm}.'
    elif tone == 'confident':
        opening = f'I am confident I can contribute as a {title} at {firm}.'
    else:
        opening = f'I am writing to apply for the {title} position at {firm}.'
    first_para = opening + (f' {study}.' if study else '')

    count = 1 if length == 'short' else 2
    evidence = _evidence(data, keywords, count)
    sentences = []
    for i, (context, bullet) in enumerate(evidence):
        lead = context[:1].upper() + context[1:]
        sentences.append(f'{lead}, I {_as_clause(bullet)}.' if i == 0 else f'I also {_as_clause(bullet)}.')
    if not sentences:
        sentences.append('[One example of work where you used the skills this job asks for.]')
    if length != 'short' and matched:
        sentences.append(f'I work with {join_names(matched[:3])}.')
    second_para = ' '.join(sentences)

    if tone == 'confident':
        closing = 'I would welcome the chance to show how I can help your team. Thank you for your time.'
    elif tone == 'friendly':
        closing = 'I would love to talk about how I could help your team. Thank you for reading.'
    else:
        closing = 'I would welcome the chance to discuss how I can help your team. Thank you for your time.'
    sign = 'Best regards,' if tone == 'friendly' else 'Yours sincerely,'
    text = '\n\n'.join([greeting, first_para, second_para, WHY_GAP, closing, f'{sign}\n{name}'])
    return Draft(text, len(text.split()), len(GAP.findall(text)))


def draft_for_user(user_id: int, *, job_title: str, company: str = '', tone: str = 'formal',
                   length: str = 'short') -> Draft:
    data, _, _ = resume_service.get(user_id)
    last = ats.latest(user_id)
    # The last ATS Check's job post helps only when it is for this job; another job's keywords would mislead.
    job_text = last[1] if last and _same_job(job_title, last[2], last[1]) else ''
    result = draft(data, job_title=job_title, company=company, tone=tone, length=length, job_text=job_text)
    with session_scope() as session:
        session.add(CoverLetter(user_id=user_id, job_title=clean_label(job_title, 160),
                                company=clean_label(company, 160),
                                tone=tone, length=length, text=result.text))
    return result


def _same_job(title: str, checked_title: str, job_text: str) -> bool:
    wanted = ' '.join(title.lower().split())
    if not wanted:
        return False
    checked = ' '.join(checked_title.lower().split())
    if checked:
        return wanted in checked or checked in wanted
    return wanted in ' '.join(job_text.lower().split())


def latest(user_id: int) -> CoverLetter | None:
    with session_scope() as session:
        return session.exec(select(CoverLetter).where(CoverLetter.user_id == user_id)
                            .order_by(col(CoverLetter.created_at).desc())).first()


def save_text(user_id: int, letter_id: int, text: str) -> Draft | None:
    """Keep the person's own edits to a draft."""
    value = text.replace('\r\n', '\n').strip()[:6000]
    with session_scope() as session:
        row = session.get(CoverLetter, letter_id)
        if row is None or row.user_id != user_id:
            return None
        row.text = value
        session.add(row)
    return Draft(value, len(value.split()), len(GAP.findall(value)))


def measure(text: str) -> Draft:
    return Draft(text, len(text.split()), len(GAP.findall(text)))


def blocks(text: str) -> list[Block]:
    return [Block('para', p) for p in text.split('\n\n')]


def export(text: str, kind: str, name: str = 'Cover_Letter') -> tuple[bytes, str]:
    content = blocks(text)
    if kind == 'docx':
        return documents.to_docx(content, 'letter', 'Cover letter'), f'{name}.docx'
    return documents.to_pdf(content, 'letter', 'Cover letter'), f'{name}.pdf'
