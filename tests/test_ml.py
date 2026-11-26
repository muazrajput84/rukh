"""ESCO import, O*NET interests, ranking evaluation and the optional trained ranker."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

from rukh.cli import main
from rukh.config import STARTER_DATA_DIR, get_settings
from rukh.db.seed import catalog_label, load_starter
from rukh.domain.skills import SkillEntry, SkillIndex
from rukh.ml import esco, evaluate, onet
from rukh.services import account, admin
from rukh.services.account import prepare_database
from rukh.services.catalog import get_catalog, invalidate_catalog

FIXTURES = Path(__file__).parent / 'fixtures'
HAS_LIGHTGBM = importlib.util.find_spec('lightgbm') is not None and importlib.util.find_spec('numpy') is not None


def starter_skills() -> list[dict]:
    return load_starter('skills.json', STARTER_DATA_DIR)['skills']


def starter_occupations() -> list[dict]:
    return load_starter('occupations.json', STARTER_DATA_DIR)['occupations']


def imported(**options: object) -> esco.ImportResult:
    return esco.import_esco(FIXTURES / 'esco', esco.ImportOptions(**options), starter_skills())  # type: ignore[arg-type]


# ESCO


def test_esco_import_reads_occupations_and_skips_incomplete_ones() -> None:
    result = imported()
    by_key = {o['key']: o for o in result.occupations}
    assert set(by_key) == {'data-analyst', 'web-content-manager', 'pharmacist'}
    assert result.skipped == {'outside filter': 0, 'too few skills': 1, 'no ISCO code': 1}
    analyst = by_key['data-analyst']
    assert analyst['isco08'] == '2511'
    assert analyst['field'] == 'Information and communication technology'
    assert analyst['summary'].startswith('Data analysts import, inspect, clean and model data.')
    assert analyst['tasks'] == ['They report findings to support decisions',
                                'They work with databases and spreadsheets']


def test_esco_skills_reuse_starter_keys_so_urdu_names_survive() -> None:
    result = imported()
    by_key = {o['key']: o for o in result.occupations}
    analyst_skills = {s['key'] for s in by_key['data-analyst']['skills']}
    assert {'sql', 'python'} <= analyst_skills
    assert 'report-writing' in {s['key'] for s in by_key['web-content-manager']['skills']}
    skills = {s['key']: s for s in result.skills}
    assert 'ایس کیو ایل' in skills['sql']['aliases']
    assert skills['communicate-with-stakeholders']['kind'] == 'soft'
    assert result.matched_starter >= 4


def test_esco_defaults_follow_isco_groups_and_pakistani_regulation() -> None:
    by_key = {o['key']: o for o in imported().occupations}
    assert by_key['data-analyst']['education'] == {'level': 4, 'fields': ['computing'], 'regulated': False}
    assert by_key['pharmacist']['education'] == {'level': 4, 'fields': ['pharmacy'], 'regulated': True}
    interests = by_key['data-analyst']['riasec']
    assert max(interests, key=interests.get) == 'I'
    assert by_key['data-analyst']['riasec_source'] == 'isco-default'


def test_esco_names_never_clash_with_each_other_or_the_starter_list() -> None:
    result = imported()
    entries = [SkillEntry(s['key'], s['label'], s.get('kind', 'technical'), tuple(s.get('aliases', [])))
               for s in result.skills]
    have = {s['key'] for s in result.skills}
    entries += [SkillEntry(s['key'], s['label'], s.get('kind', 'technical'), tuple(s.get('aliases', [])))
                for s in starter_skills() if s['key'] not in have]
    SkillIndex(entries)  # raises DuplicateAliasError on a clash


def test_esco_filter_and_missing_files() -> None:
    result = imported(isco_prefixes=('25',))
    assert {o['key'] for o in result.occupations} == {'data-analyst', 'web-content-manager'}
    assert result.skipped['outside filter'] == 2
    with pytest.raises(esco.ESCOImportError, match=r'occupations_en\.csv'):
        esco.import_esco(FIXTURES / 'onet', esco.ImportOptions(), starter_skills())


def test_starter_careers_are_kept_and_win_on_the_same_key() -> None:
    result = imported()
    kept = esco.merge_starter(result, starter_skills(), starter_occupations())
    by_key = {o['key']: o for o in result.occupations}
    assert kept == len(starter_occupations())
    assert len(result.occupations) == len(starter_occupations()) + 1
    assert by_key['data-analyst']['source'] == 'starter'
    assert by_key['web-content-manager']['source'] == 'esco'


def test_imported_catalogue_loads_and_starter_can_be_restored(db: None) -> None:
    result = imported()
    esco.merge_starter(result, starter_skills(), starter_occupations())
    esco.write_catalogue(result, get_settings().data_dir / 'catalog', version='esco-test', source='ESCO test')
    load_starter.cache_clear()
    prepare_database(force_seed=True)
    catalog = get_catalog()
    assert 'web-content-manager' in catalog.occupations
    assert len(catalog.occupations) == len(starter_occupations()) + 1
    assert catalog_label() == 'the imported ESCO catalogue'
    assert main(['use-starter']) == 0
    invalidate_catalog()
    assert 'web-content-manager' not in get_catalog().occupations
    assert catalog_label() == 'Rukh’s starter catalogue'


# O*NET


def test_onet_interests_are_rescaled_averaged_and_applied() -> None:
    interests = onet.load_interests(FIXTURES / 'onet' / 'Interests.txt')
    assert set(interests) == {'15-2051.00', '15-2051.01'}
    assert interests['15-2051.00']['I'] == pytest.approx(91.7)
    crosswalk = onet.load_crosswalk(FIXTURES / 'onet' / 'crosswalk.csv')
    assert crosswalk['2511'] == ['15-2051']
    assert onet.profile_for('2511', interests, crosswalk) == {'R': 17, 'I': 83, 'A': 25, 'S': 25, 'E': 42, 'C': 83}
    occupations = [{'key': 'a', 'isco08': '2511', 'riasec': {}}, {'key': 'b', 'isco08': '2262', 'riasec': {'R': 1}}]
    assert onet.enrich(occupations, interests, crosswalk) == 1
    assert occupations[0]['riasec_source'] == 'onet'
    assert occupations[1]['riasec'] == {'R': 1}


# Evaluation


def test_ranking_measures() -> None:
    ranked = ['a', 'b', 'c', 'd']
    assert evaluate.hit_at(ranked, {'c': 1}) == 1.0
    assert evaluate.hit_at(ranked, {'d': 1}) == 0.0
    assert evaluate.reciprocal_rank(ranked, {'b': 1}) == 0.5
    assert evaluate.ndcg_at(ranked, {'b': 1}) == pytest.approx(0.6309, abs=1e-4)
    assert evaluate.ndcg_at(ranked, {'a': 2, 'b': 1}) == pytest.approx(1.0)
    assert evaluate.ndcg_at(ranked, {}) == 0.0


def test_formula_beats_random_on_synthetic_profiles(db: None) -> None:
    catalog = get_catalog()
    profiles = evaluate.synthetic(catalog, 80, seed=3)
    results = evaluate.evaluate(profiles, catalog, seed=3)
    assert set(results) == {'Rukh formula', 'Skills only', 'Interests only', 'Skill overlap (Jaccard)',
                            'Random order'}
    assert results['Rukh formula']['ndcg_at_5'] > results['Random order']['ndcg_at_5'] + 0.3
    assert results['Rukh formula']['hit_at_3'] >= results['Interests only']['hit_at_3']


def test_labelled_profiles_are_read_from_json_lines(db: None, tmp_path: Path) -> None:
    path = tmp_path / 'labels.jsonl'
    lines = [
        {'id': 'p1', 'skills': ['Python', 'sql', 'unknown thing'], 'relevant': {'data-analyst': 3, 'nope': 2},
         'education': [{'level': 4, 'field': 'computing', 'in_progress': True}]},
        {'id': 'p2', 'skills': ['accounting'], 'relevant': ['accountant'],
         'interests': {'R': 10, 'I': 30, 'A': 10, 'S': 30, 'E': 50, 'C': 90}},
    ]
    path.write_text('\n'.join(json.dumps(line) for line in lines) + '\n\n', encoding='utf-8')
    profiles = evaluate.load_jsonl(path, get_catalog())
    assert [p.id for p in profiles] == ['p1', 'p2']
    assert profiles[0].profile.skills == {'python', 'sql'}
    assert profiles[0].relevance == {'data-analyst': 3}
    assert profiles[1].relevance == {'accountant': 1}
    assert profiles[1].profile.interests is not None
    path.write_text('{"id": 1, "skills": [\n', encoding='utf-8')
    with pytest.raises(evaluate.EvaluationError, match='Line 1'):
        evaluate.load_jsonl(path, get_catalog())


def test_evaluate_command_saves_a_report_for_the_admin_console(db: None) -> None:
    assert main(['evaluate', '--synthetic', '40', '--seed', '5']) == 0
    info = admin.model_info()
    assert info.evaluation is not None
    assert info.evaluation['dataset']['synthetic'] is True
    assert 'Rukh formula' in info.evaluation['methods']


@pytest.mark.skipif(not HAS_LIGHTGBM, reason='the optional ml extra is not installed')
def test_trained_ranker_cross_validates_and_writes_a_model_card(db: None) -> None:
    from rukh.ml import ranker

    catalog = get_catalog()
    profiles = evaluate.synthetic(catalog, 60, seed=11)
    scores = ranker.cross_validate(profiles, catalog, folds=3, seed=11)
    assert 0.0 <= scores['ndcg_at_5'] <= 1.0
    assert main(['train-ranker', '--synthetic', '60', '--seed', '11']) == 0
    folder = get_settings().data_dir / 'models'
    assert (folder / 'ranker.txt').exists()
    card = (folder / 'model_card.md').read_text(encoding='utf-8')
    assert 'never used to rank careers for students' in card
    assert admin.model_info().trained_model


def test_make_admin_command(db: None) -> None:
    account.create_demo_account('demo-password-1')
    assert main(['make-admin', 'nobody@example.com']) == 1
    assert main(['make-admin', account.DEMO_EMAIL]) == 0
    assert admin.audit_log()[0].action == 'admin.granted'
    assert main(['make-admin', account.DEMO_EMAIL, '--remove']) == 0
