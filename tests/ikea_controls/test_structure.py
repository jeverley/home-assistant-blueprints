"""Checks on the blueprint's structure, which no gesture would catch on its own."""
import itertools

from sim import BUTTONS, GESTURES, declared_inputs, input_refs, load_blueprint


def trigger_ids_in_conditions(bp):
    ids = []
    for option in bp['actions'][0]['choose']:
        ids += [c['id'] for c in option['conditions'] if c['condition'] == 'trigger']
    return ids


def test_one_trigger_for_each_button_and_gesture():
    bp = load_blueprint()
    ids = [t['id'] for t in bp['triggers']]
    expected = [f'{b}_{g}' for g, b in itertools.product(GESTURES, BUTTONS)]
    assert sorted(ids) == sorted(expected), ids


def test_every_trigger_has_exactly_one_action_option():
    bp = load_blueprint()
    ids = [t['id'] for t in bp['triggers']]
    used = trigger_ids_in_conditions(bp)
    assert sorted(used) == sorted(ids), (sorted(used), sorted(ids))


def test_trigger_targets_match_their_button():
    bp = load_blueprint()
    for t in bp['triggers']:
        assert t['target']['entity_id'] == f"{t['id'].split('_')[0]}_buttons", t['id']


def test_triggers_are_switched_off_by_their_own_button():
    bp = load_blueprint()
    assert bp['trigger_variables'] == {f'{b}_buttons': f'{b}_buttons' for b in BUTTONS}
    for t in bp['triggers']:
        b = t['id'].split('_')[0]
        assert t['enabled'] == f'{{{{ {b}_buttons | count > 0 }}}}', t['id']


def test_every_input_used_is_declared_and_every_declared_input_is_used():
    bp = load_blueprint()
    declared = set(declared_inputs(bp))
    body = {k: v for k, v in bp.items() if k != 'blueprint'}
    used = input_refs(body)
    assert used - declared == set(), f'undeclared: {sorted(used - declared)}'
    assert declared - used == set(), f'unused: {sorted(declared - used)}'


def test_per_button_variables_have_every_button():
    bp = load_blueprint()
    for name in ('virtual_double_press', 'double_press_delay', 'max_loops'):
        assert list(bp['variables'][name]) == list(BUTTONS), name


def test_every_input_has_a_name_description_and_default():
    for key, spec in declared_inputs(load_blueprint()).items():
        assert spec.get('name') and spec.get('description'), key
        assert 'default' in spec, key


def test_parallel_mode():
    # Each press needs its own run, so one button's wait is never cut short
    # by another button.
    bp = load_blueprint()
    assert bp['mode'] == 'parallel'
    assert bp['max_exceeded'] == 'silent'
