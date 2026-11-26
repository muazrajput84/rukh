"""Replace default interest profiles with O*NET occupational interest data.

O*NET (the US Occupational Information Network, https://www.onetcenter.org) publishes RIASEC interest ratings for
every O*NET-SOC occupation in Interests.txt, under the Creative Commons Attribution 4.0 licence. Two files are needed:

    Interests.txt   tab separated: O*NET-SOC Code, Element Name, Scale ID, Data Value, ...
                    rows with Scale ID "OI" hold the interest level from 1 (low) to 7 (high)
    crosswalk.csv   comma separated, two columns: an ISCO-08 unit group and an O*NET-SOC or SOC code,
                    for example 2511,15-2051.00 or 2511,15-2051. A SOC code without the .00 matches every
                    O*NET occupation under it. The BLS ISCO-08 to SOC crosswalk can be reshaped into this form.

Several O*NET occupations can map to one ISCO-08 group; their ratings are averaged. Ratings are rescaled from the
1 to 7 range to Rukh's 0 to 100 range with (value - 1) / 6 x 100.
"""

from __future__ import annotations

import csv
import re
from pathlib import Path
from typing import Any

AREAS = {'Realistic': 'R', 'Investigative': 'I', 'Artistic': 'A', 'Social': 'S', 'Enterprising': 'E',
         'Conventional': 'C'}


class ONetError(Exception):
    """A file is missing or does not have the expected columns."""


def load_interests(path: Path) -> dict[str, dict[str, float]]:
    """O*NET-SOC code to RIASEC scores from 0 to 100."""
    if not path.exists():
        raise ONetError(f'{path} does not exist.')
    scores: dict[str, dict[str, float]] = {}
    with path.open(encoding='utf-8-sig', newline='') as handle:
        reader = csv.DictReader(handle, delimiter='\t')
        needed = ('O*NET-SOC Code', 'Element Name', 'Scale ID', 'Data Value')
        missing = [c for c in needed if c not in (reader.fieldnames or [])]
        if missing:
            raise ONetError(f'{path.name} has no column named {", ".join(missing)}.')
        for row in reader:
            letter = AREAS.get(row['Element Name'].strip())
            if row['Scale ID'].strip() != 'OI' or letter is None:
                continue
            value = float(row['Data Value'])
            scores.setdefault(row['O*NET-SOC Code'].strip(), {})[letter] = round((value - 1) / 6 * 100, 1)
    return {code: s for code, s in scores.items() if len(s) == len(AREAS)}


def load_crosswalk(path: Path) -> dict[str, list[str]]:
    """ISCO-08 unit group to O*NET-SOC or SOC codes. A header row, if present, is skipped."""
    if not path.exists():
        raise ONetError(f'{path} does not exist.')
    links: dict[str, list[str]] = {}
    with path.open(encoding='utf-8-sig', newline='') as handle:
        for row in csv.reader(handle):
            if len(row) < 2:
                continue
            isco = re.sub(r'\D', '', row[0])[:4]
            soc = row[1].strip()
            if len(isco) == 4 and re.fullmatch(r'\d{2}-\d{4}(\.\d{2})?', soc):
                links.setdefault(isco, []).append(soc)
    return links


def profile_for(isco: str, interests: dict[str, dict[str, float]], crosswalk: dict[str, list[str]]) -> \
        dict[str, int] | None:
    """The averaged O*NET interest profile for an ISCO-08 unit group, or None when nothing maps to it."""
    matched: list[dict[str, float]] = []
    for soc in crosswalk.get(isco, []):
        if '.' in soc:
            if soc in interests:
                matched.append(interests[soc])
        else:
            matched += [s for code, s in interests.items() if code.startswith(soc + '.')]
    if not matched:
        return None
    return {letter: round(sum(m[letter] for m in matched) / len(matched)) for letter in 'RIASEC'}


def enrich(occupations: list[dict[str, Any]], interests: dict[str, dict[str, float]],
           crosswalk: dict[str, list[str]]) -> int:
    """Replace each occupation's interest profile where O*NET data exists. Returns how many were updated."""
    updated = 0
    for occupation in occupations:
        profile = profile_for(str(occupation.get('isco08', '')), interests, crosswalk)
        if profile is None:
            continue
        occupation['riasec'] = profile
        occupation['riasec_source'] = 'onet'
        updated += 1
    return updated
