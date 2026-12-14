"""A small simulator for the IKEA RODRET, SOMRIG, TRADFRI and STYRBAR controls blueprint.

It loads the blueprint with a set of inputs, models just enough of Home
Assistant (button event entities, the button triggers, parallel and restart
modes, delays, and the template functions, conditions and actions the
blueprint uses), and
replays button gestures on a clock that counts milliseconds.

It is a test aid, not a Home Assistant emulator: only what the blueprint uses
is modelled. The action inputs are given `test.record` steps, which note the
time and their rendered data, so a test can check what ran and when.
"""
from __future__ import annotations

import ast
import datetime as dt
import heapq
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from jinja2 import Environment, StrictUndefined

REPO = Path(__file__).resolve().parents[2]
BLUEPRINT = REPO / 'blueprints/automation/ikea_E1743-E2201-E2213-E2313_control-anything.yaml'
EPOCH = dt.datetime(2026, 12, 6, 12, 0, tzinfo=dt.timezone.utc)

# Home Assistant ends every hold after this long, even if the button is still
# held down.
HOLD_LIMIT_MS = 30_000

BUTTONS = ('on', 'off', 'left', 'right')
GESTURES = ('press', 'double', 'hold', 'release')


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


def recorder(name, duration=0, **data):
    """An action input that notes when it ran, under this name.

    With a `duration` in milliseconds the action then takes that long to
    finish, as a service call does when Home Assistant waits for a device,
    such as a blind, to respond.
    """
    step = {'action': 'test.record', 'data': {'name': name, **data}}
    if duration:
        step['duration'] = duration
    return [step]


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


def as_datetime(value, default=None):
    try:
        return dt.datetime.fromisoformat(str(value))
    except ValueError:
        return default


@dataclass
class Call:
    at: int
    name: str
    data: dict = field(default_factory=dict)


class Stop(Exception):
    """A condition step failed, or a stop step ran, which ends the run."""


# --- The world ---------------------------------------------------------------

class World:
    """One automation built from the blueprint, and the remotes it listens to.

    `entities` maps each button event entity to its (device, area). Gestures
    are queued with press(), multi_press() and hold(), then run() plays
    them in time order. Times are milliseconds from the start.
    """

    def __init__(self, inputs, entities, blueprint=None, wakes_first=True, start_lag=0):
        self.bp = load_blueprint(blueprint)
        spec = declared_inputs(self.bp)
        values = {k: v.get('default') for k, v in spec.items()}
        unknown = set(inputs) - set(values)
        assert not unknown, f'not inputs of the blueprint: {sorted(unknown)}'
        values.update(inputs)
        self.inputs = values
        self.entities = entities
        self.trigger_variables = resolve(self.bp.get('trigger_variables') or {}, values)
        self.variables = resolve(self.bp['variables'], values)
        self.actions = resolve(self.bp['actions'], values)
        self.mode = self.bp['mode']
        assert self.mode in ('parallel', 'restart'), f'mode {self.mode} is not modelled'
        self.max_runs = self.bp.get('max', 10)
        # Which goes first when a run's delay or wait ends on the same
        # millisecond as an event. Home Assistant can do either.
        self._wake_order, self._event_order = (0, 1) if wakes_first else (1, 0)
        # How long a run takes to get going after its trigger, as when Home
        # Assistant is busy, so events can arrive before the run's first step.
        self.start_lag = start_lag

        self.env = Environment(undefined=StrictUndefined)
        self.env.globals.update(
            as_datetime=as_datetime,
            device_id=lambda e: self.entities[e][0],
            area_id=lambda e: self.entities[e][1],
            states=lambda e: self.states[e]['state'],
            state_attr=lambda e, name: self.states[e]['attributes'].get(name),
        )
        self.triggers, self.setup_errors = self._set_up_triggers(resolve(self.bp['triggers'], values))
        self.now = 0
        self.states = {e: {'entity_id': e, 'state': 'unknown', 'attributes': {'event_type': None}}
                       for e in entities}
        self.calls: list[Call] = []
        self.runs = 0           # runs started
        self.dropped = 0        # triggers dropped because max runs were in progress
        self._queue = []
        self._seq = 0
        self._active = {}       # run id -> the run, as a generator
        self._run_id = 0
        self._tokens = {}       # run id -> the token of the wake it is waiting for
        self._waits = {}        # run id -> the rendered triggers of its wait_for_trigger
        self._holds = {}        # (trigger index, entity) -> hold session id

    def _set_up_triggers(self, triggers):
        """The triggers Home Assistant attaches, and the errors it logs.

        A trigger's enabled template is rendered once, with only the trigger
        variables. Home Assistant logs an error for an enabled trigger with no
        entities and leaves it out, but still attaches the rest.
        """
        variables = {}
        for key, value in self.trigger_variables.items():
            variables[key] = self.render(value, variables)
        attached, errors = [], []
        for trig in triggers:
            if self.render(trig.get('enabled', True), variables) is False:
                continue
            if not trig['target']['entity_id']:
                errors.append(trig['id'])
                continue
            attached.append(trig)
        return attached, errors

    # --- Gestures ---------------------------------------------------------

    def press(self, entity, at):
        """A short press, which the remote reports as it is released."""
        self._event(entity, at, 'press_end')

    def multi_press(self, entity, at, count=2):
        """A double (or longer) press reported by the remote itself, as SOMRIG does."""
        self._event(entity, at, 'multi_press', press_count=count)

    def hold(self, entity, at, duration):
        """Holding a button down for `duration` milliseconds, then letting go."""
        self._event(entity, at, 'long_press_start')
        self._event(entity, at + duration, 'long_press_end')

    def unavailable(self, entity, at):
        """The remote dropping off the network, which fires no button trigger."""
        self._event(entity, at, None)

    def rename(self, entity, at):
        """Renaming the entity, which changes its attributes but not its state."""
        self._push(at, self._event_order, ('rename', entity))

    def _event(self, entity, at, event_type, **attributes):
        assert entity in self.entities, f'unknown entity {entity}'
        self._push(at, self._event_order, ('event', entity, event_type, attributes))

    # --- Running ----------------------------------------------------------

    def run(self, until=None):
        """Play queued gestures and timers in time order, up to `until` if given.

        At the same millisecond, runs waking from a delay or wait go before
        a new event unless the World was made with wakes_first=False, and
        events go in the order they were queued.
        """
        while self._queue and (until is None or self._queue[0][0] <= until):
            at, _, _, item = heapq.heappop(self._queue)
            self.now = at
            kind = item[0]
            if kind == 'wake':
                _, run_id, token = item
                if run_id in self._active and self._tokens.get(run_id) == token:
                    self._waits.pop(run_id, None)
                    self._step(run_id)
            elif kind == 'event':
                self._handle_event(*item[1:])
            elif kind == 'rename':
                self._rename(item[1])
            elif kind == 'hold_repeat':
                _, index, entity, session, count = item
                if self._holds.get((index, entity)) == session:
                    self._hold_repeat(index, entity, session, count)
        if until is not None:
            self.now = until
        return self

    def _push(self, at, order, item):
        self._seq += 1
        heapq.heappush(self._queue, (at, order, self._seq, item))

    def _timestamp(self):
        return (EPOCH + dt.timedelta(milliseconds=self.now)).isoformat(timespec='milliseconds')

    def _handle_event(self, entity, event_type, attributes):
        from_state = self.states[entity]
        if event_type is None:
            to_state = {'entity_id': entity, 'state': 'unavailable', 'attributes': {}}
        else:
            to_state = {'entity_id': entity, 'state': self._timestamp(),
                        'attributes': {'event_type': event_type, **attributes}}
        self.states[entity] = to_state
        # Runs waiting in wait_for_trigger hear the event as well as the
        # automation's own triggers.
        self._notify_waits(entity, from_state, to_state)
        for index, trig in enumerate(self.triggers):
            if entity not in trig['target']['entity_id']:
                continue
            platform = trig['trigger']
            options = trig.get('options') or {}
            fired = False
            if platform == 'button.pressed':
                if 'press_count' in options:
                    fired = (event_type == 'multi_press'
                             and attributes.get('press_count') == options['press_count'])
                else:
                    fired = event_type == 'press_end'
            elif platform == 'button.held':
                if event_type == 'long_press_start':
                    session = (self.now, self._seq)
                    self._holds[(index, entity)] = session
                    self._fire(index, entity, from_state, to_state, repeat_count=0)
                    self._schedule_repeat(index, entity, session, 1)
                elif event_type == 'long_press_end':
                    self._holds.pop((index, entity), None)
            elif platform == 'button.hold_ended':
                fired = event_type == 'long_press_end'
            else:
                raise NotImplementedError(f'trigger {platform}')
            if fired:
                self._fire(index, entity, from_state, to_state)

    def _rename(self, entity):
        from_state = self.states[entity]
        to_state = {**from_state, 'attributes': {**from_state['attributes'],
                                                 'friendly_name': 'Renamed'}}
        self.states[entity] = to_state
        # A state_changed event with the same state, which no button trigger
        # fires on but a wait for any change of the entity hears.
        self._notify_waits(entity, from_state, to_state)

    def _notify_waits(self, entity, from_state, to_state):
        for run_id, triggers in list(self._waits.items()):
            for index, trig in enumerate(triggers):
                if self._wait_matches(trig, entity):
                    del self._waits[run_id]
                    self._step(run_id, {'trigger': {
                        'id': trig.get('id', str(index)), 'idx': str(index),
                        'platform': 'event', 'event': {
                            'event_type': 'state_changed',
                            'data': {'entity_id': entity, 'old_state': from_state,
                                     'new_state': to_state}}}})
                    break

    @staticmethod
    def _wait_matches(trig, entity):
        # Home Assistant refuses a templated target or entity_id on button and
        # state triggers in a wait, so only the state_changed event trigger,
        # whose event_data takes templates, is modelled.
        assert trig['trigger'] == 'event' and trig['event_type'] == 'state_changed', trig
        return trig['event_data']['entity_id'] == entity

    def _schedule_repeat(self, index, entity, session, count):
        interval = duration_ms(self.triggers[index]['options']['interval'])
        at = session[0] + count * interval
        if at - session[0] < HOLD_LIMIT_MS:
            self._push(at, self._event_order, ('hold_repeat', index, entity, session, count))

    def _hold_repeat(self, index, entity, session, count):
        state = self.states[entity]
        self._fire(index, entity, state, state, repeat_count=count)
        self._schedule_repeat(index, entity, session, count + 1)

    def _fire(self, index, entity, from_state, to_state, **extra):
        trig = self.triggers[index]
        trigger = {'id': trig['id'], 'idx': str(index), 'platform': trig['trigger'],
                   'entity_id': entity, 'from_state': from_state, 'to_state': to_state, **extra}
        if self.mode == 'restart':
            # A new trigger cancels the run in progress.
            self._active.clear()
        elif len(self._active) >= self.max_runs:
            self.dropped += 1
            return
        self._run_id += 1
        self.runs += 1
        self._active[self._run_id] = self._execute(trigger)
        self._step(self._run_id)

    def _step(self, run_id, value=None):
        """Carry a run on until it waits or ends. `value` is what its wait heard."""
        try:
            request = self._active[run_id].send(value)
        except StopIteration:
            del self._active[run_id]
            self._tokens.pop(run_id, None)
            return
        kind, ms = request[0], request[1]
        if kind == 'wait':
            self._waits[run_id] = request[2]
        self._seq += 1
        self._tokens[run_id] = self._seq
        self._push(self.now + ms, self._wake_order, ('wake', run_id, self._seq))

    # --- Script execution -------------------------------------------------

    def render(self, value, variables):
        if isinstance(value, str):
            if '{{' in value or '{%' in value:
                return native(self.env.from_string(value).render(**variables))
            return value
        if isinstance(value, dict):
            return {k: self.render(v, variables) for k, v in value.items()}
        if isinstance(value, list):
            return [self.render(v, variables) for v in value]
        return value

    def _execute(self, trigger):
        variables = {'trigger': trigger}
        for key, value in self.variables.items():
            variables[key] = self.render(value, variables)
        if self.start_lag:
            yield ('delay', self.start_lag)
        try:
            yield from self._sequence(self.actions, variables)
        except Stop:
            pass

    def _sequence(self, steps, variables):
        for step in steps or []:
            yield from self._action(step, variables)

    def _action(self, step, variables):
        if step.get('enabled') is False:
            return
        if 'choose' in step:
            for option in step['choose']:
                if all(self._condition(c, variables) for c in option.get('conditions', [])):
                    yield from self._sequence(option['sequence'], variables)
                    return
            yield from self._sequence(step.get('default'), variables)
        elif 'if' in step:
            branch = 'then' if all(self._condition(c, variables) for c in step['if']) else 'else'
            yield from self._sequence(step.get(branch), variables)
        elif 'sequence' in step:
            yield from self._sequence(step['sequence'], variables)
        elif 'delay' in step:
            wait = duration_ms(self.render(step['delay'], variables))
            if wait > 0:
                yield ('delay', wait)
        elif 'wait_for_trigger' in step:
            assert step.get('continue_on_timeout', True), 'only continue_on_timeout is modelled'
            triggers = self.render(step['wait_for_trigger'], variables)
            timeout = duration_ms(self.render(step['timeout'], variables))
            heard = yield ('wait', timeout, triggers)
            variables['wait'] = {'trigger': heard['trigger'] if heard else None,
                                 'remaining': None}
        elif 'repeat' in step:
            loop = step['repeat']
            outer = variables.get('repeat')
            index = 0
            while True:
                index += 1
                variables['repeat'] = {'index': index, 'first': index == 1}
                if 'count' in loop and index > int(self.render(loop['count'], variables)):
                    break
                if 'while' in loop and not all(self._condition(c, variables) for c in loop['while']):
                    break
                yield from self._sequence(loop['sequence'], variables)
                if 'until' in loop and all(self._condition(c, variables) for c in loop['until']):
                    break
                assert index < 10_000, 'runaway repeat'
            variables['repeat'] = outer
        elif 'variables' in step:
            for key, value in step['variables'].items():
                variables[key] = self.render(value, variables)
        elif 'stop' in step:
            raise Stop
        elif 'condition' in step:
            if not self._condition(step, variables):
                raise Stop
        elif step.get('action') == 'test.record':
            data = self.render(dict(step.get('data') or {}), variables)
            self.calls.append(Call(self.now, data.pop('name'), data))
            if step.get('duration'):
                yield ('delay', step['duration'])
        else:
            raise NotImplementedError(f'step {step}')

    def _condition(self, cond, variables):
        if isinstance(cond, str):
            cond = {'condition': 'template', 'value_template': cond}
        kind = cond['condition']
        if kind == 'trigger':
            ids = cond['id'] if isinstance(cond['id'], list) else [cond['id']]
            return variables['trigger']['id'] in ids
        if kind == 'template':
            result = self.render(cond['value_template'], variables)
            return result is True or (isinstance(result, str) and result.lower() == 'true')
        raise NotImplementedError(f'condition {kind}')

    # --- Results ----------------------------------------------------------

    def names(self):
        return [c.name for c in self.calls]

    def timeline(self):
        return [(c.at, c.name) for c in self.calls]


def duration_ms(value):
    if isinstance(value, (int, float)):
        return float(value) * 1000
    if isinstance(value, dict):
        return (float(value.get('hours', 0)) * 3_600_000 + float(value.get('minutes', 0)) * 60_000
                + float(value.get('seconds', 0)) * 1000 + float(value.get('milliseconds', 0)))
    raise NotImplementedError(f'duration {value!r}')


# --- Test setup ----------------------------------------------------------------

REMOTES = {
    'office': ('device_office', 'office'),
    'bedroom': ('device_bedroom', 'bedroom'),
}


def button(remote, name):
    return f'event.{remote}_remote_{name}_button'


def setup(remotes=('office',), wakes_first=True, slow=None, start_lag=0, **inputs):
    """A World with every action input recording "<button> <gesture>".

    Each record also notes the button entity, remote_device, remote_area and,
    for holds, the repeat count. `slow` maps some of these names to how many
    milliseconds that action takes to finish. Other inputs are passed through,
    so a test sets only what it is about.
    """
    slow = dict(slow or {})
    entities = {button(r, b): REMOTES[r] for r in remotes for b in BUTTONS}
    values = {f'{b}_buttons': [button(r, b) for r in remotes] for b in BUTTONS}
    for b in BUTTONS:
        for gesture, key in (('press', 'press'), ('double', 'double_press'),
                             ('hold', 'hold'), ('release', 'release')):
            extra = {'repeat': '{{ trigger.repeat_count }}'} if gesture == 'hold' else {}
            values[f'{b}_{key}_action'] = recorder(
                f'{b} {gesture}', duration=slow.pop(f'{b} {gesture}', 0), entity='{{ trigger.entity_id }}',
                device='{{ remote_device }}', area='{{ remote_area }}', **extra)
    assert not slow, f'no such action: {sorted(slow)}'
    values.update(inputs)
    return World(values, entities, wakes_first=wakes_first, start_lag=start_lag)
