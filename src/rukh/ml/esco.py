"""Import occupations and skills from ESCO into Rukh's catalogue format.

ESCO (European Skills, Competences, Qualifications and Occupations) is published by the European Commission and
may be reused under the Commission's open data licence. Download the English CSV package from
https://esco.ec.europa.eu/en/use-esco/download and point the importer at the unzipped folder. Three files are read:

    occupations_en.csv                conceptUri, iscoGroup, preferredLabel, altLabels, description
    skills_en.csv                     conceptUri, skillType, reuseLevel, preferredLabel, altLabels, description
    occupationSkillRelations_en.csv   occupationUri, relationType (essential or optional), skillUri

ESCO does not say which education a job needs in Pakistan, or which interests suit it. Those are filled in with
documented defaults: the entry level comes from the ILO skill level of the ISCO-08 major group, the fields of study
and Pakistani regulation from the ISCO-08 group, and the interest profile from the ISCO-08 sub-major group. The
interest defaults are replaced by O*NET values when O*NET data is added (see onet.py).

Skills whose names match Rukh's starter skills keep the starter key, label and Urdu aliases, so learning resources
and existing profiles keep working after an import.
"""

from __future__ import annotations

import csv
import hashlib
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from rukh.domain.text import clean_label, normalise

ESSENTIAL_WEIGHT = 1.0
OPTIONAL_WEIGHT = 0.4
MAX_ALIASES = 6

# ILO skill level of each ISCO-08 major group, expressed as Rukh's education levels
# (0 below Matric, 1 Matric, 2 Intermediate or DAE, 3 associate degree, 4 bachelor's).
LEVEL_BY_MAJOR = {'1': 4, '2': 4, '3': 3, '4': 2, '5': 1, '6': 1, '7': 2, '8': 1, '9': 0, '0': 2}

SUB_MAJOR = {
    '01': 'Armed forces', '02': 'Armed forces', '03': 'Armed forces',
    '11': 'Senior management', '12': 'Management', '13': 'Production and services management',
    '14': 'Hospitality and retail management',
    '21': 'Science and engineering', '22': 'Health', '23': 'Teaching', '24': 'Business and administration',
    '25': 'Information and communication technology', '26': 'Legal, social and cultural',
    '31': 'Science and engineering support', '32': 'Health support', '33': 'Business and administration support',
    '34': 'Legal, social and cultural support', '35': 'ICT support',
    '41': 'Office support', '42': 'Customer services', '43': 'Records and accounts clerks', '44': 'Office support',
    '51': 'Personal services', '52': 'Sales', '53': 'Personal care', '54': 'Protective services',
    '61': 'Agriculture', '62': 'Forestry and fishery', '63': 'Agriculture',
    '71': 'Building trades', '72': 'Metal and machinery trades', '73': 'Handicraft and printing',
    '74': 'Electrical and electronics trades', '75': 'Food, wood and garment trades',
    '81': 'Plant and machine operation', '82': 'Assembly', '83': 'Driving and mobile plant',
    '91': 'Cleaning and helping', '92': 'Agricultural labour', '93': 'Construction and transport labour',
    '94': 'Food preparation', '95': 'Street sales and services', '96': 'Refuse and other elementary work',
}

# Holland codes by ISCO-08 group. The longest matching prefix wins.
RIASEC_BY_GROUP = {
    '0': 'REC', '11': 'ECS', '12': 'ECS', '13': 'ERC', '14': 'ESC',
    '21': 'IRC', '211': 'IRC', '212': 'ICR', '213': 'IRS', '214': 'RIC', '215': 'RIC', '216': 'AIR',
    '22': 'ISR', '221': 'ISR', '222': 'SIR', '226': 'ISC',
    '23': 'SAI', '24': 'ECI', '241': 'CEI', '242': 'ECS', '243': 'EAS', '25': 'ICR', '251': 'ICR', '252': 'RIC',
    '26': 'ASE', '261': 'EIS', '262': 'CIA', '263': 'SAI', '264': 'AIS', '265': 'ASE',
    '31': 'RIC', '32': 'SIR', '33': 'CES', '34': 'SAE', '35': 'RIC',
    '41': 'CES', '42': 'CSE', '43': 'CEI', '44': 'CSE',
    '51': 'SER', '52': 'ESC', '53': 'SRC', '54': 'RSE',
    '61': 'RIC', '62': 'RIC', '63': 'RCS',
    '71': 'RCI', '72': 'RIC', '73': 'ARC', '74': 'RIC', '75': 'RCA',
    '81': 'RCI', '82': 'RCE', '83': 'RCE',
    '91': 'RCS', '92': 'RCS', '93': 'RCS', '94': 'RSC', '95': 'ESR', '96': 'RCS',
}
CODE_SCORES = (80, 65, 50)
OTHER_SCORE = 25

# Fields of study by ISCO-08 group. The longest matching prefix wins; an empty list means any field.
FIELDS_BY_GROUP: dict[str, list[str]] = {
    '0': [], '1': ['business', 'economics'],
    '211': ['physical-sciences'], '212': ['maths-stats'], '213': ['life-sciences', 'agriculture'],
    '214': ['eng-civil', 'eng-mechanical', 'eng-other'], '2142': ['eng-civil'], '2144': ['eng-mechanical'],
    '215': ['eng-electrical'], '216': ['arts-design', 'eng-civil'],
    '221': ['medicine'], '222': ['nursing'], '2262': ['pharmacy'], '225': ['life-sciences'], '22': ['allied-health'],
    '23': ['education', 'general'], '241': ['business', 'economics'], '242': ['business'],
    '243': ['business', 'languages-media'], '25': ['computing'],
    '261': ['law'], '262': ['social-sciences'], '263': ['social-sciences', 'psychology'], '2634': ['psychology'],
    '264': ['languages-media'], '265': ['arts-design'],
    '31': ['eng-other', 'physical-sciences'], '314': ['agriculture', 'life-sciences'],
    '32': ['allied-health', 'nursing'],
    '33': ['business'], '341': ['law', 'social-sciences'], '342': [], '343': ['arts-design', 'languages-media'],
    '35': ['computing', 'eng-electrical'],
    '4': ['general', 'business'], '5': [], '6': ['agriculture'],
    '7': ['eng-other'], '74': ['eng-electrical'], '8': ['eng-other'], '9': [],
}
# Professions that need a specific degree and council registration in Pakistan (PMDC, PNC, PCP, PBC and PEC).
REGULATED_GROUPS = ('221', '222', '2262', '2611', '2142', '2144', '215')


class ESCOImportError(Exception):
    """The folder is missing a file or a file does not have the columns ESCO publishes."""


@dataclass(frozen=True, slots=True)
class ImportOptions:
    isco_prefixes: tuple[str, ...] = ()
    """Only occupations whose ISCO-08 code starts with one of these, for example ('25', '2411'). Empty means all."""
    limit: int | None = None
    max_essential: int = 15
    max_optional: int = 10
    min_skills: int = 3


@dataclass
class ImportResult:
    skills: list[dict[str, Any]]
    occupations: list[dict[str, Any]]
    matched_starter: int = 0
    skipped: dict[str, int] = field(default_factory=dict)


def _longest(table: dict[str, Any], code: str, default: Any) -> Any:
    for size in range(len(code), 0, -1):
        if code[:size] in table:
            return table[code[:size]]
    return default


def riasec_for(isco: str) -> dict[str, int]:
    code = _longest(RIASEC_BY_GROUP, isco, 'RIC')
    scores = {letter: OTHER_SCORE for letter in 'RIASEC'}
    for letter, value in zip(code, CODE_SCORES, strict=False):
        scores[letter] = value
    return scores


def education_for(isco: str) -> dict[str, Any]:
    fields = list(_longest(FIELDS_BY_GROUP, isco, []))
    regulated = any(isco.startswith(g) for g in REGULATED_GROUPS)
    return {'level': LEVEL_BY_MAJOR.get(isco[:1], 2), 'fields': fields[:1] if regulated else fields,
            'regulated': regulated}


def slug(text: str) -> str:
    value = re.sub(r'[^a-z0-9]+', '-', normalise(text)).strip('-')
    return value[:60].strip('-') or 'item'


def _read(path: Path, required: Iterable[str]) -> list[dict[str, str]]:
    if not path.exists():
        raise ESCOImportError(f'{path.name} is missing from {path.parent}.')
    with path.open(encoding='utf-8-sig', newline='') as handle:
        reader = csv.DictReader(handle)
        missing = [c for c in required if c not in (reader.fieldnames or [])]
        if missing:
            raise ESCOImportError(f'{path.name} has no column named {", ".join(missing)}.')
        return list(reader)


def _labels(value: str) -> list[str]:
    return [clean_label(v, 80) for v in re.split(r'[\n|]', value or '') if clean_label(v, 80)]


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r'(?<=[.!?])\s+', clean_label(text, 2000)) if s.strip()]


def _title(label: str) -> str:
    label = clean_label(label, 120)
    return label[:1].upper() + label[1:]


def _starter_first(uris: list[str], rows: dict[str, dict[str, str]], starter: dict[str, Any]) -> list[str]:
    """Skills students already know by name (the starter list) come first, then ESCO's own order."""
    return sorted(uris, key=lambda u: normalise(rows.get(u, {}).get('preferredLabel', '')) not in starter)


def import_esco(folder: Path, options: ImportOptions, starter_skills: list[dict[str, Any]]) -> ImportResult:
    """Read the ESCO CSV files and build skills and occupations in Rukh's catalogue format."""
    occupations = _read(folder / 'occupations_en.csv', ('conceptUri', 'iscoGroup', 'preferredLabel'))
    skills = _read(folder / 'skills_en.csv', ('conceptUri', 'preferredLabel'))
    relations = _read(folder / 'occupationSkillRelations_en.csv', ('occupationUri', 'relationType', 'skillUri'))

    starter_names: dict[str, dict[str, Any]] = {}
    for item in starter_skills:
        for name in [item['label'], *item.get('aliases', [])]:
            starter_names.setdefault(normalise(name), item)
    starter_keys = {item['key'] for item in starter_skills}

    by_occupation: dict[str, list[tuple[str, bool]]] = {}
    for row in relations:
        link_essential = row['relationType'].strip().lower() == 'essential'
        by_occupation.setdefault(row['occupationUri'], []).append((row['skillUri'], link_essential))
    skill_rows = {row['conceptUri']: row for row in skills}

    result = ImportResult([], [], skipped={'outside filter': 0, 'too few skills': 0, 'no ISCO code': 0})
    # Starter names stay reserved even for starter skills no occupation uses, because those skills remain in the
    # database and two skills may never share a name.
    used_names: dict[str, str] = {name: item['key'] for name, item in starter_names.items()}
    added_aliases: dict[str, int] = {}
    skill_keys: dict[str, str] = {}
    skills_out: dict[str, dict[str, Any]] = {}
    occupation_keys: set[str] = set()

    def skill_key(uri: str) -> str | None:
        if uri in skill_keys:
            return skill_keys[uri]
        row = skill_rows.get(uri)
        if row is None:
            return None
        label = clean_label(row['preferredLabel'], 80)
        norm = normalise(label)
        # A starter skill is recognised by the ESCO name, the name without a bracketed note, or any ESCO alias.
        names = [label, re.sub(r'\s*\(.*?\)', '', label), *_labels(row.get('altLabels', ''))]
        starter = next((starter_names[normalise(n)] for n in names if normalise(n) in starter_names), None)
        if starter is not None:
            key = starter['key']
            if key not in skills_out:
                skills_out[key] = {**starter, 'aliases': list(starter.get('aliases', [])), 'source': 'starter'}
                for name in [starter['label'], *starter.get('aliases', [])]:
                    used_names.setdefault(normalise(name), key)
                result.matched_starter += 1
        elif norm in used_names:
            key = used_names[norm]
        else:
            key = slug(label)
            if key in skills_out or key in starter_keys:
                # Keys must not depend on import order, so a clash takes a suffix from the ESCO address.
                key = f'{key[:52]}-{hashlib.sha1(uri.encode()).hexdigest()[:6]}'
            kind = 'soft' if row.get('reuseLevel', '').strip().lower() == 'transversal' else 'technical'
            skills_out[key] = {'key': key, 'label': _title(label), 'kind': kind, 'aliases': [], 'related': {},
                               'esco_uri': uri, 'source': 'esco'}
            used_names[norm] = key
        entry = skills_out[key]
        for alias in _labels(row.get('altLabels', '')):
            if added_aliases.get(key, 0) >= MAX_ALIASES:
                break
            alias_norm = normalise(alias)
            if alias_norm and alias_norm not in used_names:
                used_names[alias_norm] = key
                entry['aliases'].append(alias)
                added_aliases[key] = added_aliases.get(key, 0) + 1
        skill_keys[uri] = key
        return key

    for row in occupations:
        isco = re.sub(r'\D', '', row.get('iscoGroup', ''))[:4]
        if len(isco) != 4:
            result.skipped['no ISCO code'] += 1
            continue
        if options.isco_prefixes and not any(isco.startswith(p) for p in options.isco_prefixes):
            result.skipped['outside filter'] += 1
            continue
        links = by_occupation.get(row['conceptUri'], [])
        essential = [uri for uri, is_essential in links if is_essential]
        optional = [uri for uri, is_essential in links if not is_essential]

        chosen = [(u, True) for u in _starter_first(essential, skill_rows, starter_names)[:options.max_essential]]
        chosen += [(u, False) for u in _starter_first(optional, skill_rows, starter_names)[:options.max_optional]]

        if len(chosen) < options.min_skills:
            result.skipped['too few skills'] += 1
            continue
        requirements: dict[str, dict[str, Any]] = {}
        for uri, is_essential in chosen:
            key = skill_key(uri)
            if key is None or key in requirements:
                continue
            requirements[key] = {'key': key, 'weight': ESSENTIAL_WEIGHT if is_essential else OPTIONAL_WEIGHT,
                                 'essential': is_essential}
        if len(requirements) < options.min_skills:
            result.skipped['too few skills'] += 1
            continue
        title = _title(row['preferredLabel'])
        key = base = slug(title)
        n = 1
        while key in occupation_keys:
            n += 1
            key = f'{base}-{n}'
        occupation_keys.add(key)
        sentences = _sentences(row.get('description', '') or row.get('definition', ''))
        summary = sentences[0] if sentences else f'{title}, ISCO-08 unit group {isco}.'
        result.occupations.append({
            'key': key, 'title': title, 'field': SUB_MAJOR.get(isco[:2], 'Other'), 'isco08': isco,
            'summary': summary[:400], 'tasks': [s.rstrip('.')[:160] for s in sentences[1:4]],
            'education': education_for(isco), 'riasec': riasec_for(isco),
            'skills': list(requirements.values()), 'esco_uri': row['conceptUri'], 'riasec_source': 'isco-default',
            'source': 'esco',
        })
        if options.limit and len(result.occupations) >= options.limit:
            break
    result.skills = list(skills_out.values())
    return result


def write_catalogue(result: ImportResult, target: Path, *, version: str, source: str,
                    label: str = 'the imported ESCO catalogue',
                    licence: str = 'European Commission, reuse with attribution') -> tuple[Path, Path]:
    """Write skills.json and occupations.json in the starter format, with the source named for the About page."""
    import json

    target.mkdir(parents=True, exist_ok=True)
    head = {'version': version, 'source': source, 'label': label, 'licence': licence}
    skills_path = target / 'skills.json'
    occupations_path = target / 'occupations.json'
    skills_path.write_text(json.dumps({**head, 'skills': result.skills}, ensure_ascii=False, indent=1),
                           encoding='utf-8')
    occupations_path.write_text(json.dumps({**head, 'occupations': result.occupations}, ensure_ascii=False,
                                           indent=1), encoding='utf-8')
    return skills_path, occupations_path


def merge_starter(result: ImportResult, starter_skills: list[dict[str, Any]],
                  starter_occupations: list[dict[str, Any]]) -> int:
    """Keep Rukh's hand-written careers next to the imported ones. A starter career wins when both use the same key,
    because its summary, tasks and Pakistani education details were written for Rukh. Returns careers kept."""
    imported = {o['key']: i for i, o in enumerate(result.occupations)}
    kept = 0
    for occupation in starter_occupations:
        item = {**occupation, 'source': 'starter'}
        if occupation['key'] in imported:
            result.occupations[imported[occupation['key']]] = item
        else:
            result.occupations.append(item)
        kept += 1
    have = {s['key'] for s in result.skills}
    for skill in starter_skills:
        if skill['key'] not in have:
            result.skills.append({**skill, 'source': 'starter'})
    return kept
