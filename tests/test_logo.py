"""The Rukh logo, Skill Map: skills as stars joined into a path that ends at a goal."""

from __future__ import annotations

import xml.etree.ElementTree as ET

import pytest
from nicegui import ui
from nicegui.testing import User

from rukh.config import STATIC_DIR
from rukh.ui import icons

pytestmark = pytest.mark.usefixtures('db')

SVG = '{http://www.w3.org/2000/svg}'


def _parse(markup: str) -> ET.Element:
    return ET.fromstring(markup.replace('<svg ', '<svg xmlns="http://www.w3.org/2000/svg" ', 1))


def test_mark_has_five_stars_a_path_and_a_goal() -> None:
    root = _parse(icons.logo_svg(26, animate=False))
    assert root.get('viewBox') == '0 0 48 48'
    assert root.get('width') == root.get('height') == '26'
    groups = {g.get('class'): g for g in root.iter(f'{SVG}g')}
    assert len(groups['rz-logo__stars'].findall(f'{SVG}circle')) == len(icons.LOGO_STARS) == 5
    paths = [p.get('d') for p in groups['rz-logo__lines'].findall(f'{SVG}path')]
    assert paths == [icons.LOGO_PATH, icons.LOGO_BRANCH]
    goal = [c for c in root.findall(f'{SVG}circle') if c.get('class') == 'rz-logo__goal']
    assert len(goal) == 1 and (goal[0].get('cx'), goal[0].get('cy')) == ('38', '12.5')


def test_mark_draws_itself_only_when_asked() -> None:
    moving = icons.logo_svg(64)
    still = icons.logo_svg(64, animate=False)
    assert 'rz-draw' in moving and 'rz-pin' in moving
    assert 'rz-draw' not in still and 'rz-pin' not in still
    assert 'stroke-width="2.4"' in icons.logo_svg(26) and 'stroke-width="1.8"' in moving


def test_mark_class_names_do_not_clash_with_status_marks() -> None:
    assert 'class="rz-mark' not in icons.logo_svg(26)


def test_browser_tab_icon_is_the_skill_map() -> None:
    root = ET.fromstring((STATIC_DIR / 'favicon.svg').read_text())
    stops = [s.get('stop-color') for s in root.iter(f'{SVG}stop')]
    assert stops == ['#2E8BFF', '#0071E3'], 'the tab icon keeps the Rukh light blue tile'
    circles = list(root.iter(f'{SVG}circle'))
    assert len(circles) == 7
    assert any(c.get('fill') == '#FFFFFF' and c.get('r') == '4.8' for c in circles)


def test_logo_tile_stays_rukh_light_blue() -> None:
    css = (STATIC_DIR / 'rukh.css').read_text()
    tile = css.split('.rz-logo {', 1)[1].split('}', 1)[0]
    assert 'linear-gradient(180deg, #2E8BFF 0%, #0071E3 100%)' in tile
    assert '#13204A' not in css.split('.rz-logo {', 1)[1].split('.rz-search', 1)[0]


async def test_sign_in_page_shows_the_new_logo(user: User) -> None:
    await user.open('/signin')
    marks = [e for e in user.find(kind=ui.html).elements if 'rz-logo__goal' in str(e.content)]
    assert marks, 'the Skill Map logo should appear on the sign-in page'
