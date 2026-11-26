"""Line icons drawn on a 24 by 24 grid. All are original paths used across the interface."""

from __future__ import annotations

PATHS: dict[str, str] = {
    'home': 'M4 10.2 12 4l8 6.2V19a1 1 0 0 1-1 1h-4.5v-5.5h-5V20H5a1 1 0 0 1-1-1z',
    'profile': 'M12 4.5a3.5 3.5 0 1 0 0 7 3.5 3.5 0 0 0 0-7zM5 20c.8-3.5 3.6-5.5 7-5.5s6.2 2 7 5.5',
    'interests': 'M12 19.5s-7.5-4.4-7.5-10A4.2 4.2 0 0 1 12 7a4.2 4.2 0 0 1 7.5 2.5c0 5.6-7.5 10-7.5 10z',
    'matches': 'M12 3.5a8.5 8.5 0 1 0 0 17 8.5 8.5 0 0 0 0-17zM12 7.8a4.2 4.2 0 1 0 0 8.4 4.2 4.2 0 0 0 0-8.4z'
               'M12 11.2a.8.8 0 1 0 0 1.6.8.8 0 0 0 0-1.6z',
    'roadmap': 'M9 4.5 3.5 6.5v13L9 17.5l6 2 5.5-2v-13L15 6.5zM9 4.5v13M15 6.5v13',
    'settings': 'M4 7.5h9M17 7.5h3M4 16.5h3M11 16.5h9M15 5.5v4M9 14.5v4',
    'search': 'M10.5 4a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13zM20 20l-4.5-4.5',
    'chevron': 'M9 5.5 15.5 12 9 18.5',
    'back': 'M14.5 5.5 8 12l6.5 6.5',
    'check': 'M5 12.5 10 17.5 19 7',
    'plus': 'M12 5v14M5 12h14',
    'minus': 'M6 12h12',
    'close': 'M6 6l12 12M18 6 6 18',
    'moon': 'M19.5 14.2A7.5 7.5 0 0 1 9.8 4.5a7.5 7.5 0 1 0 9.7 9.7z',
    'sun': 'M12 7.5a4.5 4.5 0 1 0 0 9 4.5 4.5 0 0 0 0-9zM12 2.5v2M12 19.5v2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4'
           'M2.5 12h2M19.5 12h2M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4',
    'menu': 'M4 7h16M4 12h16M4 17h16',
    'education': 'M12 5 2.5 9.5 12 14l9.5-4.5zM6.5 11.5v4c1.5 1.4 3.4 2 5.5 2s4-.6 5.5-2v-4',
    'trend': 'M5 17 10 12l3 3 6-7M14 8h5v5',
    'thumb': 'M7 11v9H4.5v-9zM7 11l4-7.5a2 2 0 0 1 2.5 2V9.5h5a2 2 0 0 1 2 2.3l-1.2 6.5a2 2 0 0 1-2 1.7H7',
    'edit': 'M15.5 5.5l3 3L9 18H6v-3zM13.5 7.5l3 3',
    'trash': 'M5 7h14M10 7V5h4v2M7 7l1 12h8l1-12',
    'shield': 'M12 3.5 5 6.2v5.3c0 4.5 3 7.6 7 9 4-1.4 7-4.5 7-9V6.2z',
    'appearance': 'M12 3.5a8.5 8.5 0 1 0 0 17zM12 3.5a8.5 8.5 0 0 1 0 17',
    'download': 'M12 4v10M7.5 9.5 12 14l4.5-4.5M5 19.5h14',
    'info': 'M12 10.5v6M12 7.2v.1',
    'help': 'M12 3.5a8.5 8.5 0 1 0 0 17 8.5 8.5 0 0 0 0-17zM12 11v5M12 7.9v.1',
    'alert': 'M12 8v5M12 16.2v.1M12 3.5a8.5 8.5 0 1 0 0 17 8.5 8.5 0 0 0 0-17z',
    'target': 'M12 3.5a8.5 8.5 0 1 0 0 17 8.5 8.5 0 0 0 0-17zM8.5 12.3l2.3 2.3 4.7-5',
    'star': 'M12 4l2.4 5 5.3.6-3.9 3.6 1 5.3L12 16l-4.8 2.5 1-5.3-3.9-3.6 5.3-.6z',
    'explore': 'M12 3.5a8.5 8.5 0 1 0 0 17 8.5 8.5 0 0 0 0-17zM15.2 8.8l-1.9 4.5-4.5 1.9 1.9-4.5z',
    'assistant': 'M5.5 5h13A1.5 1.5 0 0 1 20 6.5V15a1.5 1.5 0 0 1-1.5 1.5H11l-4.5 3.5v-3.5h-1A1.5 1.5 0 0 1 4 15V6.5'
                 'A1.5 1.5 0 0 1 5.5 5z',
    'resume': 'M13.5 3.5H7A1.5 1.5 0 0 0 5.5 5v14A1.5 1.5 0 0 0 7 20.5h10a1.5 1.5 0 0 0 1.5-1.5V8.5zM13.5 3.5v5h5'
              'M9 12.5h6M9 16h4',
    'ats': 'M12 3.5a8.5 8.5 0 1 0 0 17 8.5 8.5 0 0 0 0-17zM8.5 12.3l2.3 2.3 4.7-5',
    'cover': 'M5 5.5h14A1.5 1.5 0 0 1 20.5 7v10a1.5 1.5 0 0 1-1.5 1.5H5A1.5 1.5 0 0 1 3.5 17V7A1.5 1.5 0 0 1 5 5.5z'
             'M4 7l8 6 8-6',
    'interview': 'M12 3.5a3 3 0 0 0-3 3V11a3 3 0 0 0 6 0V6.5a3 3 0 0 0-3-3zM6 11a6 6 0 0 0 12 0M12 17v3.5',
    'overview': 'M4.5 4.5h6v6h-6zM13.5 4.5h6v6h-6zM4.5 13.5h6v6h-6zM13.5 13.5h6v6h-6z',
    'providers': 'M5 4.5h14V10H5zM5 14h14v5.5H5zM8 7.25h.01M8 16.75h.01',
    'model': 'M5 19.5v-6M10 19.5V5M15 19.5v-9M20 19.5V16',
    'resources': 'M4.5 5.5H10a2 2 0 0 1 2 2v12a2 2 0 0 0-2-2H4.5zM19.5 5.5H14a2 2 0 0 0-2 2v12a2 2 0 0 1 2-2h5.5z',
    'feedback': 'M5.5 5h13A1.5 1.5 0 0 1 20 6.5V15a1.5 1.5 0 0 1-1.5 1.5H11l-4.5 3.5v-3.5h-1A1.5 1.5 0 0 1 4 15V6.5'
                'A1.5 1.5 0 0 1 5.5 5zM8.5 9.5h7M8.5 12.5h4',
    'audit': 'M12 3.5 5 6.2v5.3c0 4.5 3 7.6 7 9 4-1.4 7-4.5 7-9V6.2zM9 12l2 2 4-4',
    'bookmark': 'M7 4.5h10v15l-5-3.6-5 3.6z',
    'compare': 'M9 4.5v15M15 4.5v15M4.5 8.5H9M15 15.5h4.5',
    'copy': 'M9 9h10.5v10.5H9zM5 15V4.5h10.5',
    'flag': 'M6 20.5V4.5M6 5h11.5l-2.5 4 2.5 4H6',
    'send': 'M12 19V5M5.5 11.5 12 5l6.5 6.5',
    'mic': 'M12 3.5a3 3 0 0 0-3 3V11a3 3 0 0 0 6 0V6.5a3 3 0 0 0-3-3zM6 11a6 6 0 0 0 12 0M12 17v3.5',
    'speaker': 'M11 5 6.5 8.5H4v7h2.5L11 19V5zM15.5 9a4 4 0 0 1 0 6M18 6.5a7.5 7.5 0 0 1 0 11',
    'speaker-off': 'M11 5 6.5 8.5H4v7h2.5L11 19V5zM16 9.5l5 5M21 9.5l-5 5',
    'stop': 'M7.5 7.5h9v9h-9z',
    'upload': 'M12 15.5V4M7.5 8.5 12 4l4.5 4.5M5 19.5h14',
    'compose': 'M15.5 4.5l4 4L10 18H6v-4zM4.5 20h15',
    'external': 'M14 4.5h5.5V10M19.5 4.5 11 13M17 13.5v5.5H5V7h5.5',
    'sparkle': 'M12 4.5l1.6 4.4 4.4 1.6-4.4 1.6L12 16.5l-1.6-4.4L6 10.5l4.4-1.6zM18.5 16l.7 1.8 1.8.7-1.8.7-.7 1.8'
               '-.7-1.8-1.8-.7 1.8-.7z',
    'refresh': 'M19.5 12a7.5 7.5 0 1 1-2.2-5.3M19.5 4.5v4h-4',
    'chevron-down': 'M5.5 9 12 15.5 18.5 9',
    'applications': 'M4 8.5h16v10.5H4zM9 8.5V6.2A1.2 1.2 0 0 1 10.2 5h3.6A1.2 1.2 0 0 1 15 6.2v2.3M4 13h16',
    'scholarships': 'M12 5 2.5 9.5 12 14l9.5-4.5zM6.5 11.5v4c1.5 1.4 3.4 2 5.5 2s4-.6 5.5-2v-4',
    'documents': 'M3.5 7A1.5 1.5 0 0 1 5 5.5h4.2l2 2H19A1.5 1.5 0 0 1 20.5 9v9A1.5 1.5 0 0 1 19 19.5H5'
                 'A1.5 1.5 0 0 1 3.5 18z',
    'letters': 'M15.5 4.5l4 4L10 18H6v-4zM4.5 20h15',
    'guides': 'M4.5 5.5H10a2 2 0 0 1 2 2v12a2 2 0 0 0-2-2H4.5zM19.5 5.5H14a2 2 0 0 0-2 2v12a2 2 0 0 1 2-2h5.5z',
    'users': 'M9 4.5a3.2 3.2 0 1 0 0 6.4 3.2 3.2 0 0 0 0-6.4zM3 19.5c.7-3.2 3.1-5 6-5s5.3 1.8 6 5M16 5a3 3 0 0 1 0 5.8'
             'M17.5 14.6c2 .5 3.2 2.1 3.5 4.9',
    'inbox': 'M4 13.5 6.5 5h11l2.5 8.5V19H4zM4 13.5h4.5l1 2h5l1-2H20',
    'careers': 'M4 8.5h16v10.5H4zM9 8.5V6.2A1.2 1.2 0 0 1 10.2 5h3.6A1.2 1.2 0 0 1 15 6.2v2.3',
    'questions': 'M12 3.5a8.5 8.5 0 1 0 0 17 8.5 8.5 0 0 0 0-17zM9.6 9.4a2.5 2.5 0 1 1 3.4 2.3c-.6.3-1 .8-1 1.5v.6'
                 'M12 16.6v.1',
    'reports': 'M5 19.5v-6M10 19.5V5M15 19.5v-9M20 19.5V16',
    'mail': 'M4.5 6h15v12h-15zM5 6.5l7 6 7-6',
    'link': 'M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1.2 1.2M14 10a4 4 0 0 0-5.7 0l-3 3'
            'a4 4 0 0 0 5.7 5.7l1.2-1.2',
    'location': 'M12 20.5s-6.5-5.6-6.5-11a6.5 6.5 0 0 1 13 0c0 5.4-6.5 11-6.5 11zM12 7.3'
                'a2.2 2.2 0 1 0 0 4.4 2.2 2.2 0 0 0 0-4.4z',
    'calendar': 'M5 6h14v13.5H5zM5 10h14M9 4v4M15 4v4',
    'clock': 'M12 3.5a8.5 8.5 0 1 0 0 17 8.5 8.5 0 0 0 0-17zM12 7.5V12l3 2',
    'lock': 'M6.5 10.5h11v9h-11zM8.5 10.5V8a3.5 3.5 0 0 1 7 0v2.5',
    'card': 'M4.5 6.5h15A1.5 1.5 0 0 1 21 8v8a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 16V8a1.5 1.5 0 0 1 1.5-1.5z'
            'M6.5 14.5h5M6.5 11h3M15.5 12.5a1.8 1.8 0 1 0 0-3.6 1.8 1.8 0 0 0 0 3.6z',
    'passport': 'M6.5 3.5h10A1.5 1.5 0 0 1 18 5v14a1.5 1.5 0 0 1-1.5 1.5h-10zM6.5 3.5v17M12 8.5'
                'a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5z',
    'medical': 'M8 4.5h8v3H8zM6 6h12a1.5 1.5 0 0 1 1.5 1.5V19A1.5 1.5 0 0 1 18 20.5H6'
               'A1.5 1.5 0 0 1 4.5 19V7.5A1.5 1.5 0 0 1 6 6zM12 10.5v6M9 13.5h6',
    'globe': 'M12 3.5a8.5 8.5 0 1 0 0 17 8.5 8.5 0 0 0 0-17zM3.5 12h17M12 3.5c2.3 2.4 3.5 5.2 3.5 8.5s-1.2 6.1-3.5 8.5'
             'M12 3.5C9.7 5.9 8.5 8.7 8.5 12s1.2 6.1 3.5 8.5',
    'eye': 'M2.5 12s3.5-6.5 9.5-6.5 9.5 6.5 9.5 6.5-3.5 6.5-9.5 6.5S2.5 12 2.5 12zM12 9.3'
           'a2.7 2.7 0 1 0 0 5.4 2.7 2.7 0 0 0 0-5.4z',
    'play': 'M8 5.5v13l10-6.5z',
    'skip': 'M6 6l8 6-8 6zM17.5 6v12',
    'arrow-right': 'M5 12h14M13.5 6.5 19 12l-5.5 5.5',
    'path': 'M4 18.5c3.4 0 4.4-3.8 7.6-3.8s3.8-6.7 7.6-6.7M19.2 5.7a2.3 2.3 0 1 0 0 4.6 2.3 2.3 0 0 0 0-4.6z',
    'heart': 'M12 19.5s-7.5-4.4-7.5-10A4.2 4.2 0 0 1 12 7a4.2 4.2 0 0 1 7.5 2.5c0 5.6-7.5 10-7.5 10z',
    'pin': 'M12 3.5a5 5 0 0 0-5 5c0 3.8 5 9 5 9s5-5.2 5-9a5 5 0 0 0-5-5z',
    'linkedin': 'M6 3.5h12A2.5 2.5 0 0 1 20.5 6v12a2.5 2.5 0 0 1-2.5 2.5H6A2.5 2.5 0 0 1 3.5 18V6A2.5 2.5 0 0 1 6 3.5z'
                'M8 10.5v6M8 7.6v.4M12 16.5v-3.8a2 2 0 0 1 4 0v3.8M12 10.5v6',
    'code': 'M8.5 8 4.5 12l4 4M15.5 8l4 4-4 4M13.5 5.5l-3 13',
    'more': 'M6 10.9a1.1 1.1 0 1 0 0 2.2 1.1 1.1 0 0 0 0-2.2zM12 10.9a1.1 1.1 0 1 0 0 2.2 1.1 1.1 0 0 0 0-2.2z'
            'M18 10.9a1.1 1.1 0 1 0 0 2.2 1.1 1.1 0 0 0 0-2.2z',
}


def svg(name: str, size: int = 17, stroke: float = 1.8) -> str:
    path = PATHS[name]
    return (f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
            f'stroke-width="{stroke}" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" '
            f'focusable="false"><path d="{path}"></path></svg>')


LOGO_PATH = 'M10.5 36.5 19 30l7.5 4.5L31 22.5l7-10'
LOGO_BRANCH = 'M19 30l-2-11'
LOGO_STARS = ((10.5, 36.5, 2.6), (19, 30, 2.9), (26.5, 34.5, 2.4), (31, 22.5, 2.9), (17, 19, 2.2))


def logo_svg(size: int = 26, animate: bool = True) -> str:
    """The Rukh mark, Skill Map: skills as stars, joined into a path that ends at a goal.

    Drawn on a 48 by 48 tile. The tile itself is the .rz-logo box, so its colour can follow the theme.
    """
    stroke = 2.4 if size < 40 else 1.8
    draw = ' class="rz-draw" pathLength="100"' if animate else ''
    pin = ' rz-pin' if animate else ''
    stars = ''.join(f'<circle cx="{x}" cy="{y}" r="{r}"></circle>' for x, y, r in LOGO_STARS)
    return (f'<svg class="rz-logo__art" width="{size}" height="{size}" viewBox="0 0 48 48" fill="none" '
            f'aria-hidden="true" focusable="false"><g class="rz-logo__lines" stroke-width="{stroke}" '
            f'stroke-linecap="round" stroke-linejoin="round"><path{draw} d="{LOGO_PATH}"></path>'
            f'<path d="{LOGO_BRANCH}"></path></g>'
            f'<g class="rz-logo__stars">{stars}</g>'
            f'<circle class="rz-logo__glow{pin}" cx="38" cy="12.5" r="7.2"></circle>'
            f'<circle class="rz-logo__goal{pin}" cx="38" cy="12.5" r="4.4"></circle></svg>')
