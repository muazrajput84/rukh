"""Resume builder: pre-filled from the profile, edited by section, exported as ATS-safe PDF or DOCX."""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass
from typing import Any

from sqlmodel import select

from rukh.db.engine import session_scope
from rukh.db.models import CVUpload, Resume, User, utcnow
from rukh.domain.text import clean_label, join_names
from rukh.services import documents, limits, profiles
from rukh.services.catalog import get_catalog
from rukh.services.documents import Block

SECTIONS = ('contact', 'summary', 'experience', 'projects', 'education', 'skills')
SECTION_TITLES = {'contact': 'Contact', 'summary': 'Summary', 'experience': 'Experience', 'projects': 'Projects',
                  'education': 'Education', 'skills': 'Skills'}
TEMPLATES = {'classic': ('Classic', 'Serif name, centred'), 'modern': ('Modern', 'Clean sans, blue headings'),
             'compact': ('Compact', 'Fits more on one page')}
MAX_ITEMS = 8
MAX_BULLETS = 6

WEAK_STARTS = {
    'responsible for': 'Handled', 'worked on': 'Handled', 'helped with': 'Supported', 'helped': 'Supported',
    'did': 'Completed', 'was involved in': 'Contributed to', 'involved in': 'Contributed to', 'made': 'Created',
    'participated in': 'Took part in', 'tasked with': 'Delivered',
}
ACTION_VERBS = ('Analysed', 'Built', 'Cleaned', 'Created', 'Designed', 'Developed', 'Improved', 'Led', 'Managed',
                'Organised', 'Presented', 'Reduced', 'Tested', 'Wrote')


def empty() -> dict[str, Any]:
    return {'contact': {'name': '', 'email': '', 'phone': '', 'city': '', 'links': ''}, 'headline': '', 'summary': '',
            'experience': [], 'projects': [], 'education': [], 'skills': [], 'certifications': []}


def _from_profile(user_id: int) -> dict[str, Any]:
    data = empty()
    with session_scope() as session:
        user = session.get(User, user_id)
    if user is None:
        return data
    data['contact']['name'] = '' if user.is_guest else user.name
    data['contact']['email'] = user.email or ''
    data['headline'] = user.headline
    data['education'] = [{'title': e.title, 'institution': e.institution,
                          'start': str(e.start_year or ''),
                          'end': 'Present' if e.in_progress else str(e.end_year or '')}
                         for e in profiles.list_education(user_id)]
    data['skills'] = [s.label for s in profiles.list_skills(user_id)]
    data['summary'] = suggest_summary(user_id, data)
    return data


def from_profile(user_id: int) -> dict[str, Any]:
    """A fresh resume built from the profile, not saved."""
    return _from_profile(user_id)


def get(user_id: int) -> tuple[dict[str, Any], str, bool]:
    """The saved resume (or one pre-filled from the profile), its template and whether it has been saved."""
    with session_scope() as session:
        row = session.exec(select(Resume).where(Resume.user_id == user_id)).first()
        if row is not None:
            merged = empty()
            merged.update(copy.deepcopy(row.data))
            return merged, row.template, True
    return _from_profile(user_id), 'classic', False


def save(user_id: int, data: dict[str, Any], template: str | None = None) -> None:
    clean = sanitise(data)
    with session_scope() as session:
        row = session.exec(select(Resume).where(Resume.user_id == user_id)).first()
        if row is None:
            row = Resume(user_id=user_id)
        row.data = clean
        if template in TEMPLATES:
            row.template = template
        row.updated_at = utcnow()
        session.add(row)


def reset_from_profile(user_id: int) -> dict[str, Any]:
    data = _from_profile(user_id)
    save(user_id, data)
    return data


def _text(value: Any, limit: int = 300) -> str:
    return clean_label(str(value or ''), limit)


def sanitise(data: dict[str, Any]) -> dict[str, Any]:
    """Keep only known fields, trim text and cap list sizes."""
    out = empty()
    contact = data.get('contact') or {}
    out['contact'] = {k: _text(contact.get(k), 160) for k in out['contact']}
    out['headline'] = _text(data.get('headline'), 160)
    out['summary'] = _text(data.get('summary'), 900)
    for item in (data.get('experience') or [])[:MAX_ITEMS]:
        out['experience'].append({'role': _text(item.get('role'), 120), 'org': _text(item.get('org'), 160),
                                  'start': _text(item.get('start'), 20), 'end': _text(item.get('end'), 20),
                                  'bullets': [_text(b, 300) for b in (item.get('bullets') or [])[:MAX_BULLETS]
                                              if _text(b)]})
    for item in (data.get('projects') or [])[:MAX_ITEMS]:
        out['projects'].append({'name': _text(item.get('name'), 120), 'tech': _text(item.get('tech'), 160),
                                'bullets': [_text(b, 300) for b in (item.get('bullets') or [])[:MAX_BULLETS]
                                            if _text(b)]})
    for item in (data.get('education') or [])[:MAX_ITEMS]:
        out['education'].append({'title': _text(item.get('title'), 160),
                                 'institution': _text(item.get('institution'), 160),
                                 'start': _text(item.get('start'), 20), 'end': _text(item.get('end'), 20)})
    out['skills'] = [s for s in (_text(x, 60) for x in (data.get('skills') or [])[:40]) if s]
    out['certifications'] = [s for s in (_text(x, 160) for x in (data.get('certifications') or [])[:10]) if s]
    return out


def _has_gap(text: str) -> bool:
    """True while a suggested [number] or other bracketed gap is still waiting to be filled in."""
    return re.search(r'\[[^\]]+\]', text) is not None


def section_status(data: dict[str, Any]) -> dict[str, bool]:
    contact = data['contact']
    return {
        'contact': bool(contact.get('name') and (contact.get('email') or contact.get('phone'))),
        'summary': len(data.get('summary', '').split()) >= 20 and not _has_gap(data.get('summary', '')),
        'experience': any(e.get('role') and e.get('bullets') for e in data.get('experience', []))
        and not any(_has_gap(b) for e in data.get('experience', []) for b in e.get('bullets', [])),
        'projects': any(p.get('name') and p.get('bullets') for p in data.get('projects', []))
        and not any(_has_gap(b) for p in data.get('projects', []) for b in p.get('bullets', [])),
        'education': bool(data.get('education')),
        'skills': len(data.get('skills', [])) >= 5,
    }


def suggest_summary(user_id: int, data: dict[str, Any] | None = None) -> str:
    """A factual summary built from the profile, with a [number] gap the person fills in."""
    catalog = get_catalog()
    with session_scope() as session:
        user = session.get(User, user_id)
    headline = (user.headline if user else '') or 'Graduate'
    matched = [s for s in profiles.list_skills(user_id) if s.matched and s.kind == 'technical']
    skills = [catalog.skills[s.key].inline if s.key else s.label for s in matched[:3]]
    target = profiles.target_key(user) if user else None
    role = catalog.occupations[target].title if target in catalog.occupations else 'entry-level'
    parts = [f'{headline} with hands-on experience in {join_names(skills)}.' if skills else f'{headline}.']
    projects = (data or {}).get('projects') or []
    if projects and projects[0].get('name'):
        parts.append(f'Built {projects[0]["name"]} and [number] other projects.')
    else:
        parts.append('Completed [number] projects that used these skills.')
    article = 'an' if role[:1].lower() in 'aeiou' else 'a'
    parts.append(f'Looking for {article} {role} role.' if target else 'Looking for an entry-level role.')
    return ' '.join(parts)


def improve_bullet(text: str) -> str:
    """Rewrite a bullet to start with an action verb and ask for a measurable result. Facts are not invented."""
    value = clean_label(text, 300).rstrip('.')
    if not value:
        return value
    value = re.sub(r'^(i|we)\s+', '', value, flags=re.IGNORECASE)
    lowered = value.lower()
    for weak, strong in WEAK_STARTS.items():
        if lowered.startswith(weak + ' '):
            value = strong + value[len(weak):]
            break
    value = value[:1].upper() + value[1:]
    if not re.search(r'\d', value) and '[' not in value:
        value += ', [result with a number]'
    return value


def blocks(data: dict[str, Any], template: str = 'classic') -> list[Block]:
    """The resume as neutral blocks, in the order ATS readers expect: summary and skills near the top."""
    out: list[Block] = []
    contact = data['contact']
    out.append(Block('title', contact.get('name') or 'Your Name'))
    line = ' · '.join(v for v in (contact.get('city'), contact.get('email'), contact.get('phone'), contact.get('links'))
                      if v)
    if line:
        out.append(Block('subtitle', line))
    if data.get('summary'):
        out += [Block('heading', 'Summary'), Block('para', data['summary'])]
    if data.get('skills'):
        out += [Block('heading', 'Skills'), Block('para', ' · '.join(data['skills']))]
    if data.get('experience'):
        out.append(Block('heading', 'Experience'))
        for item in data['experience']:
            when = ' to '.join(x for x in (item.get('start'), item.get('end')) if x)
            out.append(Block('row', item.get('role', ''), when))
            if item.get('org'):
                out.append(Block('small', item['org']))
            out += [Block('bullet', b) for b in item.get('bullets', [])]
    if data.get('projects'):
        out.append(Block('heading', 'Projects'))
        for item in data['projects']:
            out.append(Block('row', item.get('name', ''), ''))
            if item.get('tech'):
                out.append(Block('small', item['tech']))
            out += [Block('bullet', b) for b in item.get('bullets', [])]
    if data.get('education'):
        out.append(Block('heading', 'Education'))
        for item in data['education']:
            when = ' to '.join(x for x in (item.get('start'), item.get('end')) if x)
            out.append(Block('row', item.get('title', ''), when))
            if item.get('institution'):
                out.append(Block('small', item['institution']))
    if data.get('certifications'):
        out.append(Block('heading', 'Certifications'))
        out += [Block('bullet', c) for c in data['certifications']]
    return out


def export(user_id: int, kind: str) -> tuple[bytes, str]:
    data, template, _ = get(user_id)
    name = (data['contact'].get('name') or 'Resume').replace(' ', '_')
    content = blocks(data, template)
    if kind == 'docx':
        return documents.to_docx(content, template, f'{name} resume'), f'{name}_Resume.docx'
    return documents.to_pdf(content, template, f'{name} resume'), f'{name}_Resume.pdf'


def pages(data: dict[str, Any], template: str) -> int:
    return documents.page_count(documents.to_pdf(blocks(data, template), template))


def word_count(data: dict[str, Any]) -> int:
    return len(documents.to_text(blocks(data)).split())


def bullets_with_numbers(data: dict[str, Any]) -> tuple[int, int]:
    items = [b for key in ('experience', 'projects') for entry in data.get(key, []) for b in entry.get('bullets', [])]
    return sum(1 for b in items if re.search(r'\d', b) and '[' not in b), len(items)


def plain_text(user_id: int) -> str:
    data, template, _ = get(user_id)
    return documents.to_text(blocks(data, template))


@dataclass(frozen=True, slots=True)
class UploadView:
    filename: str
    pages: int
    skills_found: list[str]
    text: str


def store_upload(user_id: int, filename: str, data: bytes) -> UploadView:
    """Read a CV, find the skills it names and keep its text for ATS checks."""
    if not limits.cv_reads_per_person.hit(str(user_id)):
        raise documents.DocumentError('You have uploaded a lot of files in the last hour. Try again a little later.')
    extracted = documents.extract_text(filename, data)
    catalog = get_catalog()
    keys = documents.find_skills(extracted.text, catalog.index.names())
    safe_name = clean_label(filename.replace('\\', '/').split('/')[-1], 200)
    with session_scope() as session:
        row = session.exec(select(CVUpload).where(CVUpload.user_id == user_id)).first()
        if row is None:
            row = CVUpload(user_id=user_id, filename=safe_name)
        row.filename = safe_name
        row.text = extracted.text[:60_000]
        row.pages = extracted.pages
        row.skills_found = keys
        row.uploaded_at = utcnow()
        session.add(row)
    return UploadView(safe_name, extracted.pages, keys, extracted.text)


def get_upload(user_id: int) -> UploadView | None:
    with session_scope() as session:
        row = session.exec(select(CVUpload).where(CVUpload.user_id == user_id)).first()
        if row is None:
            return None
        return UploadView(row.filename, row.pages, list(row.skills_found), row.text)


def remove_upload(user_id: int) -> None:
    with session_scope() as session:
        row = session.exec(select(CVUpload).where(CVUpload.user_id == user_id)).first()
        if row is not None:
            session.delete(row)
