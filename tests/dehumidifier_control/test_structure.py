"""The blueprint's inputs are declared, used and described."""
from sim import declared_inputs, input_refs, load_blueprint

# The dehumidifier has no sensible default, so the user must pick one.
REQUIRED = {'dehumidifier'}


def test_every_input_is_declared_and_used():
    bp = load_blueprint()
    declared = set(declared_inputs(bp))
    body = {k: v for k, v in bp.items() if k != 'blueprint'}
    used = input_refs(body)
    assert used <= declared, f'used but not declared: {sorted(used - declared)}'
    assert declared <= used, f'declared but not used: {sorted(declared - used)}'


def test_every_input_has_a_name_description_and_default():
    for key, spec in declared_inputs(load_blueprint()).items():
        assert spec.get('name'), f'{key} has no name'
        if key in REQUIRED:
            assert 'default' not in spec, f'{key} should have no default'
            continue
        assert spec.get('description'), f'{key} has no description'
        assert 'default' in spec, f'{key} has no default'


def test_setpoint_inputs_are_bound_for_templates():
    bp = load_blueprint()
    for key in ('setpoint_min_change', 'setpoint_settle_time'):
        assert bp['trigger_variables'][key] == key, key


def test_source_url_points_at_this_file():
    url = load_blueprint()['blueprint']['source_url']
    assert url.endswith('/blueprints/automation/dehumidifier_control.yaml'), url


def _target_triggers(bp):
    return [t for t in bp['triggers']
            if t.get('trigger') == 'state' and t.get('entity_id') == 'target_humidity_sensor']


def test_target_trigger_reacts_straight_away():
    immediate = [t for t in _target_triggers(load_blueprint()) if 'for' not in t]
    assert len(immediate) == 1, immediate
    assert immediate[0]['to'] is None


def test_settle_trigger_waits_for_the_settle_time():
    settled = [t for t in _target_triggers(load_blueprint()) if t.get('id') == 'target_settled']
    assert len(settled) == 1, settled
    assert settled[0]['for'] == 'setpoint_settle_time'
    assert settled[0]['to'] is None
    assert 'setpoint_settle_time' in settled[0]['enabled']


def test_stale_trigger_waits_for_the_settle_time():
    stale = [t for t in load_blueprint()['triggers'] if t.get('id') == 'setpoint_stale']
    assert len(stale) == 1, stale
    assert stale[0]['trigger'] == 'template'
    assert stale[0]['for'] == 'setpoint_settle_time'
    assert 'setpoint_settle_time' in stale[0]['enabled']
    assert 'target_humidity_sensor' in stale[0]['enabled']


def test_setpoint_inputs_share_a_section():
    section = load_blueprint()['blueprint']['input']['setpoint']
    assert section['name'] == 'Setpoint updates'
    assert list(section['input']) == ['setpoint_min_change', 'setpoint_settle_time']
