"""Command line: run the app, load and import data, manage accounts, and evaluate the ranking."""

from __future__ import annotations

import argparse
import getpass
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

from rukh import __version__


def _prepare_environment() -> None:
    """Keep NiceGUI's per-browser storage inside the Rukh data folder. Must run before NiceGUI is imported."""
    from rukh.config import get_settings

    settings = get_settings()
    storage = settings.ensure_data_dir() / 'sessions'
    os.environ.setdefault('NICEGUI_STORAGE_PATH', str(storage.resolve()))


def _cmd_run(args: argparse.Namespace) -> int:
    if args.no_browser:
        os.environ['RUKH_OPEN_BROWSER'] = 'false'
    if args.port:
        os.environ['RUKH_PORT'] = str(args.port)
    if args.host:
        os.environ['RUKH_HOST'] = args.host
    from rukh.config import get_settings, reset_settings

    reset_settings()
    _prepare_environment()
    settings = get_settings()
    local = settings.host in ('127.0.0.1', 'localhost', '::1')
    shown_host = 'localhost' if local or settings.host in ('0.0.0.0', '::') else settings.host
    hosted = os.environ.get('RENDER_EXTERNAL_HOSTNAME', '').strip()
    if hosted:
        print(f'Rukh {__version__} is starting at https://{hosted} (served over HTTPS by the hosting service)')
    else:
        print(f'Rukh {__version__} is starting at http://{shown_host}:{settings.port}')
    if not local and not hosted:
        print(f'Warning: Rukh is listening on {settings.host}, so other devices on this network can open it over '
              'plain http. Do this only on a network you trust, and never with the demo accounts.')
    from rukh.services import account, samples, setup_check

    account.prepare_database()
    for line in account.apply_fixed_accounts():
        print(line)
    print(samples.apply())
    for line in setup_check.ai_status():
        print(line)
    for problem in setup_check.env_findings():
        print(f'Check: {problem}')
    print('Press Ctrl+C to stop.')
    from rukh.main import start

    start()
    return 0


def _cmd_seed(args: argparse.Namespace) -> int:
    _prepare_environment()
    from rukh.services.account import create_demo_account, prepare_database

    report = prepare_database(force_seed=args.force)
    state = 'loaded' if report.changed else 'already up to date'
    print(f'Starter catalogue {state}: {report.skills} skills, {report.occupations} careers ({report.version}).')
    if args.demo:
        from rukh.config import get_settings
        from rukh.services.account import DEMO_EMAIL, save_demo_details
        from rukh.services.auth import AuthError

        # The demo student's password is always the one chosen in .env (RUKH_DEMO_PASSWORD) or given here; Rukh
        # never makes one up, and never prints it, so it cannot end up in a hosting service's logs.
        password = args.password or get_settings().demo_password
        if not password:
            print(f'The demo student ({DEMO_EMAIL}) needs a password. Add RUKH_DEMO_PASSWORD=your-password to .env, '
                  'then run this again or start Rukh.')
            return 0
        try:
            user = create_demo_account(password)
        except AuthError as error:
            print(f'The demo password was not accepted: {error}', file=sys.stderr)
            return 1
        print(f'Demo student ready: {user.email} / the password you set')
        path = save_demo_details()
        print(f'These sign-in details are saved in {path} for this computer only.')
    return 0


def _cmd_secure_demo(_: argparse.Namespace) -> int:
    _prepare_environment()
    from rukh.services.account import prepare_database, secure_demo_accounts

    prepare_database()
    message = secure_demo_accounts()
    if message:
        print(message)
    return 0


def _cmd_setup_owner(args: argparse.Namespace) -> int:
    """Make the administrator account of the person who runs Rukh, with the password in .env (RUKH_ADMIN_PASSWORD)
    or one given here; --ask types one instead (hidden). Rukh does not make up a password."""
    _prepare_environment()
    from rukh.config import get_settings
    from rukh.services import auth
    from rukh.services.account import (
        apply_fixed_accounts,
        owner_email,
        owner_exists,
        owner_ready,
        prepare_database,
        setup_owner,
    )

    prepare_database()
    email = owner_email()
    if args.new_password:
        # Forgotten password: both accounts go back to the passwords in .env.
        for line in apply_fixed_accounts():
            print(line)
        return 0
    if owner_ready():
        print(f'Administrator account: {email}')
        if args.password:
            print('It already exists, so its password was not changed. Its password is the one in .env '
                  '(RUKH_ADMIN_PASSWORD), set again each time Rukh starts.')
        return 0
    if owner_exists():
        print(f'An account already uses {email}. It becomes the administrator with the new password below, and its '
              'old password stops working.')
    if args.password:
        try:
            setup_owner(args.password)
        except auth.AuthError as error:
            print(error, file=sys.stderr)
            return 1
        print(f'Administrator account ready: {email}')
        return 0
    if not args.ask:
        fixed = get_settings().admin_password
        if fixed:
            try:
                setup_owner(fixed)
            except auth.AuthError as error:
                print(f'RUKH_ADMIN_PASSWORD in .env was not accepted: {error}', file=sys.stderr)
                return 1
            print(f'Administrator account ready: {email}, with the password in .env (RUKH_ADMIN_PASSWORD).')
            return 0
        print(f'No administrator password yet. Add RUKH_ADMIN_PASSWORD=your-password to .env; Rukh then sets up '
              f'{email} with it every time it starts.')
        return 0
    if not sys.stdin.isatty():
        print(f'No administrator account yet. Run "uv run rukh setup-owner" to create {email}.')
        return 1
    print(f'Choose the password for {email}: at least {auth.MIN_PASSWORD} characters. Nothing is shown as you type.')
    try:
        for _ in range(3):
            first = getpass.getpass('  Password: ')
            if getpass.getpass('  Type it again: ') != first:
                print('  The two passwords are different. Try again.')
                continue
            try:
                setup_owner(first)
            except auth.AuthError as error:
                print(f'  {error}')
                continue
            print(f'Administrator account ready. Sign in as {email} with this password.')
            return 0
    except (KeyboardInterrupt, EOFError):
        print('')
    print('The administrator account was not created.')
    return 1


def _cmd_share_check(_: argparse.Namespace) -> int:
    """Explain what sharing means and fix what can be fixed, before the public link opens."""
    _prepare_environment()
    from rukh.services.account import (
        DEMO_ADMIN_EMAIL,
        DEMO_EMAIL,
        administrators,
        prepare_database,
        secure_demo_accounts,
    )

    prepare_database()
    changed = secure_demo_accounts()
    print('Before you share Rukh')
    print('')
    print('  * Anyone who has the link can open Rukh, create an account and use it until you close the tunnel window.')
    print('    Send the link only to people you trust. Everything they enter is stored on this computer.')
    if changed:
        print(f'  * {changed}')
    admins = administrators()
    if admins:
        print('  * These accounts can open the Admin Console and see every account\'s name and email:')
        for name, email in admins:
            note = ' (demo account)' if email == DEMO_ADMIN_EMAIL else ''
            print(f'      {name} <{email}>{note}')
        print('    Make sure each one has a strong password that only its owner knows.')
        print('    Remove an administrator with: uv run rukh make-admin EMAIL --remove')
    print(f'  * The demo student ({DEMO_EMAIL}) signs in with RUKH_DEMO_PASSWORD from .env. To keep it private while '
          'the link is open, change that password in .env and start Rukh again first.')
    print('')
    return 0


def _cmd_samples(args: argparse.Namespace) -> int:
    from rukh.services import samples
    from rukh.services.account import prepare_database

    prepare_database()
    if args.remove:
        print(f'Removed {samples.remove()} sample students. Set RUKH_SAMPLE_ACCOUNTS=false in .env so they are not '
              'added again at the next start.')
    elif samples.present():
        print('The sample students are already in the Admin Console.')
    else:
        print(f'Added {samples.create()} sample students to the Admin Console.')
    return 0


def _cmd_reset_password(args: argparse.Namespace) -> int:
    _prepare_environment()
    from rukh.services import auth
    from rukh.services.account import prepare_database

    prepare_database()
    password = args.password or getpass.getpass('New password: ')
    try:
        auth.reset_password(args.email, password)
    except auth.AuthError as error:
        print(error, file=sys.stderr)
        return 1
    print(f'Password changed for {auth.normalise_email(args.email)}. Every open session was signed out.')
    print('If the account was locked after wrong passwords while Rukh is running, the lock ends within 5 minutes.')
    return 0


def _cmd_cleanup(_: argparse.Namespace) -> int:
    _prepare_environment()
    from rukh.services import auth
    from rukh.services.account import prepare_database

    prepare_database()
    print(f'Removed {auth.cleanup_guests()} expired guest session(s).')
    return 0


def _cmd_make_admin(args: argparse.Namespace) -> int:
    _prepare_environment()
    from rukh.services import admin
    from rukh.services.account import prepare_database

    prepare_database()
    try:
        admin.make_admin(args.email, admin=not args.remove)
    except admin.AdminError as error:
        print(error, file=sys.stderr)
        return 1
    state = 'no longer' if args.remove else 'now'
    print(f'{args.email} is {state} an administrator. Sign out and in again to see the change.')
    return 0


def _cmd_import_esco(args: argparse.Namespace) -> int:
    _prepare_environment()
    from rukh.config import STARTER_DATA_DIR, get_settings
    from rukh.db.seed import load_starter
    from rukh.ml import esco, onet
    from rukh.services.account import prepare_database

    starter_skills = load_starter('skills.json', STARTER_DATA_DIR)['skills']
    starter_occupations = load_starter('occupations.json', STARTER_DATA_DIR)['occupations']
    prefixes = tuple(p.strip() for p in (args.isco or '').split(',') if p.strip())
    options = esco.ImportOptions(isco_prefixes=prefixes, limit=args.limit)
    try:
        result = esco.import_esco(Path(args.folder), options, starter_skills)
    except esco.ESCOImportError as error:
        print(error, file=sys.stderr)
        return 1
    if not result.occupations:
        print('No occupations matched. Check the folder and the --isco filter.', file=sys.stderr)
        return 1
    imported = len(result.occupations)
    source = f'ESCO {args.esco_version} (European Commission)'
    if args.onet_interests:
        if not args.crosswalk:
            print('--crosswalk is needed with --onet-interests.', file=sys.stderr)
            return 1
        try:
            updated = onet.enrich(result.occupations, onet.load_interests(Path(args.onet_interests)),
                                  onet.load_crosswalk(Path(args.crosswalk)))
        except onet.ONetError as error:
            print(error, file=sys.stderr)
            return 1
        print(f'O*NET interest profiles added to {updated} of {imported} careers.')
        source += ' with O*NET interests'
    kept = 0 if args.replace_starter else esco.merge_starter(result, starter_skills, starter_occupations)
    target = get_settings().data_dir / 'catalog'
    version = f'esco-{args.esco_version}-{datetime.now(UTC).strftime("%Y%m%d%H%M")}'
    esco.write_catalogue(result, target, version=version, source=source)
    skipped = ', '.join(f'{n} {reason}' for reason, n in result.skipped.items() if n)
    print(f'Imported {imported} careers and {len(result.skills)} skills'
          + (f', kept {kept} starter careers' if kept else '') + '.')
    print(f'{result.matched_starter} ESCO skills matched starter skills and keep their Urdu names.')
    if skipped:
        print(f'Skipped: {skipped}.')
    print(f'Catalogue written to {target}.')
    if args.apply:
        load_starter.cache_clear()
        report = prepare_database(force_seed=True)
        print(f'Loaded into the database: {report.occupations} careers. Restart Rukh to use it.')
    else:
        print('Rukh loads it the next time it starts. Add --apply to load it now.')
    return 0


def _cmd_use_starter(_: argparse.Namespace) -> int:
    _prepare_environment()
    from rukh.config import get_settings
    from rukh.db.seed import load_starter
    from rukh.services.account import prepare_database

    folder = get_settings().data_dir / 'catalog'
    removed = 0
    for name in ('skills.json', 'occupations.json'):
        path = folder / name
        if path.exists():
            path.unlink()
            removed += 1
    load_starter.cache_clear()
    report = prepare_database(force_seed=True)
    print(('Removed the imported catalogue. ' if removed else '') + f'Using the starter catalogue: '
          f'{report.occupations} careers.')
    return 0


def _labelled(args: argparse.Namespace) -> tuple[list, str, bool] | None:
    from rukh.ml import evaluate
    from rukh.services.catalog import get_catalog

    catalog = get_catalog()
    if args.data:
        try:
            profiles = evaluate.load_jsonl(Path(args.data), catalog)
        except evaluate.EvaluationError as error:
            print(error, file=sys.stderr)
            return None
        return profiles, Path(args.data).name, False
    return evaluate.synthetic(catalog, args.synthetic, args.seed), 'synthetic profiles from the catalogue', True


def _cmd_evaluate(args: argparse.Namespace) -> int:
    _prepare_environment()
    from rukh.config import get_settings
    from rukh.ml import evaluate, ranker
    from rukh.services.account import prepare_database
    from rukh.services.catalog import get_catalog

    prepare_database()
    loaded = _labelled(args)
    if loaded is None:
        return 1
    profiles, name, synthetic_data = loaded
    catalog = get_catalog()
    extra = {}
    if args.with_ranker:
        try:
            extra['Trained ranker (5-fold)'] = ranker.cross_validate(profiles, catalog, seed=args.seed)
        except ranker.RankerUnavailable as error:
            print(error, file=sys.stderr)
    results = evaluate.evaluate(profiles, catalog, seed=args.seed, extra=extra)
    print(f'{len(profiles)} profiles ({name}), {len(catalog.occupations)} careers\n')
    print(evaluate.table(results))
    data = evaluate.report(results, dataset=name, profiles=len(profiles), synthetic_data=synthetic_data,
                           seed=args.seed)
    path = evaluate.write_report(data, get_settings().data_dir / 'models')
    print(f'\nSaved to {path}. The Admin Console shows it under Ranking Model.')
    if synthetic_data:
        print(evaluate.SYNTHETIC_NOTE)
    return 0


def _cmd_train_ranker(args: argparse.Namespace) -> int:
    _prepare_environment()
    from rukh.config import get_settings
    from rukh.ml import evaluate, ranker
    from rukh.services.account import prepare_database
    from rukh.services.catalog import get_catalog

    prepare_database()
    loaded = _labelled(args)
    if loaded is None:
        return 1
    profiles, name, synthetic_data = loaded
    catalog = get_catalog()
    try:
        cv = ranker.cross_validate(profiles, catalog, seed=args.seed)
        model = ranker.train(profiles, catalog, seed=args.seed)
    except ranker.RankerUnavailable as error:
        print(error, file=sys.stderr)
        return 1
    formula_scores = evaluate.measure([(evaluate.formula(p, catalog), p.relevance) for p in profiles])
    model_path, card_path = ranker.save(model, get_settings().data_dir / 'models', dataset=name,
                                        profiles=len(profiles), synthetic_data=synthetic_data, cv=cv,
                                        formula_scores=formula_scores, seed=args.seed)
    print(evaluate.table({'Rukh formula': formula_scores, 'Trained ranker (5-fold)': cv}))
    print(f'\nModel saved to {model_path}, model card to {card_path}.')
    print('The app keeps ranking with the formula; the model is for comparison in the report.')
    return 0


def _cmd_check_ai(_: argparse.Namespace) -> int:
    """Says where Rukh reads its keys, whether each AI service answers, and what to fix. Check AI.bat runs this."""
    import asyncio
    from pathlib import Path

    from rukh.config import get_settings
    from rukh.services import providers, setup_check, voice

    settings = get_settings()
    print(f'Rukh reads its keys from: {Path(".env").resolve()}')
    problems = setup_check.env_findings()
    for problem in problems:
        print(f'  Fix: {problem}')
    print('')
    working = 0
    for key, name in (('groq', 'Groq'), ('gemini', 'Google Gemini')):
        if not providers.configured(key):
            print(f'{name}: no key in .env')
            continue
        ok, note = asyncio.run(providers.check(key))
        working += ok
        print(f'{name}: {"working" if ok else "NOT working"}. {note}')
    print('')
    for line in setup_check.ai_status():
        print(line)
    if settings.gemini_api_key and settings.gemini_model != providers.GEMINI_DEFAULT:
        print(f'Tip: set RUKH_GEMINI_MODEL={providers.GEMINI_DEFAULT} in .env (new Gemini keys cannot use older '
              'models).')
    if not voice.services():
        print('Voice needs a Gemini or Groq key. A Gemini key is free from aistudio.google.com.')
    print('')
    print('All set: close this window and start Rukh again.' if working and not problems else
          'After fixing, save .env, then close and reopen Rukh so it reads the file again.')
    return 0 if working else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog='rukh', description='Rukh career guidance workspace.')
    parser.add_argument('--version', action='version', version=f'Rukh {__version__}')
    commands = parser.add_subparsers(dest='command')

    run = commands.add_parser('run', help='start the web app (default)')
    run.add_argument('--port', type=int, help='port to listen on (default 8080)')
    run.add_argument('--host', help='address to listen on (default 127.0.0.1)')
    run.add_argument('--no-browser', action='store_true', help='do not open a browser window')
    run.set_defaults(func=_cmd_run)

    seed = commands.add_parser('seed', help='load the starter catalogue into the database')
    seed.add_argument('--force', action='store_true', help='reload even if the catalogue is up to date')
    seed.add_argument('--demo', action='store_true', help='also create the demo student')
    seed.add_argument('--password', help='password for the demo account')
    seed.set_defaults(func=_cmd_seed)

    sample = commands.add_parser('samples', help='add the sample students to the Admin Console, or remove them')
    sample.add_argument('--remove', action='store_true', help='remove the sample students and everything they own')
    sample.set_defaults(func=_cmd_samples)

    reset = commands.add_parser('reset-password', help='set a new password for an account')
    reset.add_argument('email')
    reset.add_argument('--password', help='new password (asked for if left out)')
    reset.set_defaults(func=_cmd_reset_password)

    owner = commands.add_parser('setup-owner', help='create your administrator account with the password in .env')
    owner.add_argument('--password', help='use this password instead of RUKH_ADMIN_PASSWORD')
    owner.add_argument('--ask', action='store_true', help='type the password yourself (hidden) instead')
    owner.add_argument('--new-password', action='store_true',
                       help='set the student and administrator passwords again from .env')
    owner.set_defaults(func=_cmd_setup_owner)

    secure = commands.add_parser('secure-demo', help='replace a published demo password with a random one')
    secure.set_defaults(func=_cmd_secure_demo)

    share = commands.add_parser('share-check', help='safety check shown before Rukh is shared with a public link')
    share.set_defaults(func=_cmd_share_check)

    check_ai = commands.add_parser('check-ai', help='check the AI keys in .env and whether each service answers')
    check_ai.set_defaults(func=_cmd_check_ai)

    cleanup = commands.add_parser('cleanup', help='delete expired guest sessions now')
    cleanup.set_defaults(func=_cmd_cleanup)

    make_admin = commands.add_parser('make-admin', help='give an account access to the Admin Console')
    make_admin.add_argument('email')
    make_admin.add_argument('--remove', action='store_true', help='take administrator access away instead')
    make_admin.set_defaults(func=_cmd_make_admin)

    esco = commands.add_parser('import-esco', help='import careers and skills from the ESCO CSV download')
    esco.add_argument('folder', help='folder with occupations_en.csv, skills_en.csv and '
                                     'occupationSkillRelations_en.csv')
    esco.add_argument('--isco', help='only ISCO-08 codes starting with these, for example 25,2411,2631')
    esco.add_argument('--limit', type=int, help='stop after this many careers')
    esco.add_argument('--esco-version', default='v1.2', help='ESCO version, for the About page (default v1.2)')
    esco.add_argument('--onet-interests', help='O*NET Interests.txt, to replace default interest profiles')
    esco.add_argument('--crosswalk', help='CSV of ISCO-08 codes and O*NET-SOC codes, needed with --onet-interests')
    esco.add_argument('--replace-starter', action='store_true', help='drop the hand-written starter careers')
    esco.add_argument('--apply', action='store_true', help='load the new catalogue into the database now')
    esco.set_defaults(func=_cmd_import_esco)

    starter = commands.add_parser('use-starter', help='remove an imported catalogue and go back to the starter one')
    starter.set_defaults(func=_cmd_use_starter)

    for name, func, text in (('evaluate', _cmd_evaluate, 'measure the ranking with Hit@3, NDCG@5 and MRR'),
                             ('train-ranker', _cmd_train_ranker, 'train the optional LightGBM ranker for comparison')):
        command = commands.add_parser(name, help=text)
        command.add_argument('--data', help='labelled profiles as JSON Lines (see rukh/ml/evaluate.py)')
        command.add_argument('--synthetic', type=int, default=300,
                             help='number of synthetic profiles when no --data is given (default 300)')
        command.add_argument('--seed', type=int, default=7, help='random seed (default 7)')
        if name == 'evaluate':
            command.add_argument('--with-ranker', action='store_true',
                                 help='also cross-validate the trained ranker (needs the ml extra)')
        command.set_defaults(func=func)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, 'func', None):
        args = parser.parse_args(['run', *(argv or [])])
    return int(args.func(args))


if __name__ == '__main__':
    sys.exit(main())
