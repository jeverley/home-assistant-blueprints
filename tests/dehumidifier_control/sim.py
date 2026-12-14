"""A small simulator for the dehumidifier control blueprint's setpoint step.

It loads the blueprint with a set of inputs, models the dehumidifier and the
humidity sensors as plain states, and runs the blueprint's own "Update
setpoint" step: its condition template and, when that passes, its
`humidifier.set_humidity` call, which moves the device's setpoint.

It keeps a clock, and each entity's `last_changed` moves when its state
changes (not when only its attributes do), as in Home Assistant.

It can also render a trigger's template, to check when a template trigger
would be true, but it does not time triggers or start runs from them.

It is a test aid, not a Home Assistant emulator. Only the template functions
and filters the step uses are modelled, and the rest of the blueprint (the
on/off and fan control) is not run.
"""
from __future__ import annotations

import ast
import datetime as dt
import re
from dataclasses import dataclass
from pathlib import Path

import yaml
from jinja2 import Environment, StrictUndefined

REPO = Path(__file__).resolve().parents[2]
BLUEPRINT = REPO / 'blueprints/automation/dehumidifier_control.yaml'

DEHUMIDIFIER = 'humidifier.dehumidifier'
TARGET = 'sensor.humidity_target'
CURRENT = 'sensor.room_humidity'
EPOCH = dt.datetime(2026, 12, 8, 18, 0, tzinfo=dt.timezone.utc)


# --- Blueprint loading -------------------------------------------------------

class Input(str):
    pass


class _Loader(yaml.SafeLoader):
    pass


_Loader.add_constructor('!input', lambda loader, node: Input(node.value))


def load_blueprint(path=None):
    return yaml.load(Path(path or BLUEPRINT).read_text(), Loader=_Loader)


def declared_inputs(bp):
    """Every input the blueprint declares, with sections flattened."""
    found = {}

    def walk(inputs):
        for key, spec in inputs.items():
            if isinstance(spec, dict) and 'input' in spec and 'selector' not in spec:
                walk(spec['input'])
            else:
                found[key] = spec or {}

    walk(bp['blueprint']['input'])
    return found


def input_refs(obj):
    """Every input name the blueprint body refers to with !input."""
    if isinstance(obj, Input):
        return {str(obj)}
    if isinstance(obj, dict):
        return set().union(*(input_refs(v) for v in obj.values())) if obj else set()
    if isinstance(obj, list):
        return set().union(*(input_refs(v) for v in obj)) if obj else set()
    return set()


def resolve(obj, inputs):
    if isinstance(obj, Input):
        return inputs[str(obj)]
    if isinstance(obj, dict):
        return {k: resolve(v, inputs) for k, v in obj.items()}
    if isinstance(obj, list):
        return [resolve(v, inputs) for v in obj]
    return obj


def find_step(actions, alias):
    for step in actions:
        if isinstance(step, dict) and step.get('alias') == alias:
            return step
    raise KeyError(f'no action step with alias {alias!r}')


# --- Templates ---------------------------------------------------------------

def native(text):
    """Home Assistant renders templates to native types where it can."""
    s = text.strip()
    if s in ('True', 'False', 'None'):
        return {'True': True, 'False': False, 'None': None}[s]
    if s and (s[0] in '[{(\'"' or re.fullmatch(r'-?\d+(\.\d+)?', s)):
        try:
            return ast.literal_eval(s)
        except (ValueError, SyntaxError):
            return s
    return s


def truthy(value):
    """How Home Assistant reads a rendered template condition."""
    if isinstance(value, str):
        return value.strip().lower() in ('true', 'on', 'yes', 'enable', '1')
    return bool(value) and value is not None


def _float(value, default=0.0):
    # Home Assistant's float filter returns the default for anything that is
    # not a number, including None and states such as unavailable.
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


# --- Simulation --------------------------------------------------------------

@dataclass
class State:
    entity_id: str
    state: str
    last_changed: dt.datetime


class States:
    """Home Assistant's `states`: called for a state, indexed for the object."""

    def __init__(self, automation):
        self._a = automation

    def __call__(self, entity_id):
        st = self._a.objects.get(entity_id)
        return st.state if st else 'unknown'

    def __getitem__(self, entity_id):
        # A missing entity gives None, as in Home Assistant.
        return self._a.objects.get(entity_id)


class Automation:
    """One automation built on the blueprint, with its own home state.

    `objects` maps an entity ID to its state object, and `attrs` to its
    attributes.
    The dehumidifier's setpoint is its `humidity` attribute and its own
    reading is `current_humidity`, as Home Assistant's humidifier entities
    report them.
    """

    def __init__(self, inputs, blueprint=None):
        self.bp = load_blueprint(blueprint)
        declared = declared_inputs(self.bp)
        self.inputs = {k: spec.get('default') for k, spec in declared.items()}
        self.inputs.update(inputs)
        missing = [k for k, v in self.inputs.items() if v is None]
        if missing:
            raise ValueError(f'inputs without a value: {missing}')
        self.variables = resolve(self.bp['trigger_variables'], self.inputs)
        self.step = resolve(find_step(self.bp['actions'], 'Update setpoint'), self.inputs)
        self.triggers = resolve(self.bp['triggers'], self.inputs)
        self.objects = {}
        self.attrs = {}
        self.now = EPOCH
        self.writes = []
        self.env = Environment(undefined=StrictUndefined)
        self.env.filters['float'] = _float
        self.env.globals.update(
            states=States(self),
            state_attr=lambda e, a: self.attrs.get(e, {}).get(a),
            is_state=lambda e, s: e in self.objects and self.objects[e].state == s,
            now=lambda: self.now,
            timedelta=dt.timedelta,
        )

    def render(self, template, **extra):
        return native(self.env.from_string(template).render(**self.variables, **extra))

    def trigger_true(self, trigger_id):
        """Whether the template trigger with this id would render true now."""
        (trig,) = [t for t in self.triggers if t.get('id') == trigger_id]
        assert trig['trigger'] == 'template', trig
        return truthy(self.render(trig['value_template']))

    def set(self, entity_id, state=None, **attrs):
        if state is not None:
            old = self.objects.get(entity_id)
            if old is None or old.state != state:
                self.objects[entity_id] = State(entity_id, state, self.now)
        self.attrs.setdefault(entity_id, {}).update(attrs)

    def advance(self, minutes=0, seconds=0):
        self.now += dt.timedelta(minutes=minutes, seconds=seconds)

    def run(self, trigger_id=None):
        """Run the setpoint step once, as every run of the automation does.

        `trigger_id` is the id of the trigger that started the run. Without
        one, the run looks like a manual one, whose trigger has no id.
        Returns the setpoint written, or None when nothing was sent.
        """
        trigger = {'platform': None} if trigger_id is None else {'id': trigger_id}
        for cond in self.step['if']:
            assert cond['condition'] == 'template', cond
            if not truthy(self.render(cond['value_template'], trigger=trigger)):
                return None
        (call,) = self.step['then']
        assert call['action'] == 'humidifier.set_humidity', call
        assert call['target']['entity_id'] == DEHUMIDIFIER, call
        value = self.render(call['data']['humidity'])
        self.attrs[DEHUMIDIFIER]['humidity'] = value
        self.writes.append(value)
        return value


def setup(device_state='on', setpoint=60, reading=65, target=60, blueprint=None, **inputs):
    """An automation with a target sensor and the dehumidifier in this state."""
    a = Automation({'dehumidifier': DEHUMIDIFIER, 'target_humidity_sensor': TARGET, **inputs},
                   blueprint=blueprint)
    a.set(DEHUMIDIFIER, device_state, humidity=setpoint, current_humidity=reading)
    a.set(TARGET, str(target))
    return a
