"""Replays real mornings through the blueprint's own learning step.

data/mornings.csv holds the two thermostats' climate entity on real mornings:
the time (UTC), the room, its reported temperature, its HVAC action and its
target. Each morning is fed, event by event, through the Learn the
warm-up time template, starting from the given learned values, and the
result is checked.
"""
import csv
import datetime as dt
from pathlib import Path

from sim import World, TZ

DATA = Path(__file__).resolve().parent / 'data' / 'mornings.csv'

# (date, room): (learned before, learned after), on the current rules.
EXPECTED = {
    ('2026-11-07', 'upstairs'): ([3.36, 8.0, 60.0, 2.5], [3.69, 8.1, 60.0, 2.54]),
    ('2026-11-07', 'downstairs'): ([3.36, 6.0, 40.0, 4.0], [3.69, 6.3, 60.3, 5.08]),
    ('2026-11-08', 'upstairs'): ([3.69, 8.1, 60.0, 2.54], [3.95, 7.4, 52.0, 2.39]),
    ('2026-11-08', 'downstairs'): ([3.69, 6.3, 60.3, 5.08], [3.95, 6.8, 50.4, 4.52]),
    # Peaked at 20.8, fell to 20.6 before the Timer ended: measured to the peak.
    ('2026-11-09', 'upstairs'): ([3.95, 7.4, 52.0, 2.39], [4.16, 7.1, 49.9, 2.33]),
    ('2026-11-09', 'downstairs'): ([3.95, 6.8, 50.4, 4.52], [4.16, 7.0, 44.4, 4.08]),
}


def load():
    out = {}
    for r in csv.DictReader(DATA.open()):
        t = dt.datetime.fromisoformat(r['time_utc'].replace('Z', '+00:00')).astimezone(TZ)
        out.setdefault((t.strftime('%Y-%m-%d'), r['room']), []).append(
            (t, float(r['current_temperature']), r['hvac_action'], float(r['target'])))
    return out


def replay(rows, learned):
    """Feed one morning through the learning template; return the learned values."""
    w = World(start=rows[0][0])
    step = next(a for a in w.bp['actions'] if a.get('alias') == 'Learn the warm-up time')
    template = step['then'][0]['variables']['state']
    learning = w.bp['variables']['learning']
    # The morning's start: our Timer raising the target, with the heating on.
    i = next(k for k, r in enumerate(rows) if r[2] == 'heating' and rows[k - 1][2] != 'heating')
    t0, room0, _, _ = rows[i]
    j = next(k for k in range(i, len(rows)) if rows[k][3] > rows[i - 1][3])
    target = rows[j][3]
    drop = next((r[0] for r in rows[j:] if r[3] < target), None)
    state = {'learn': {'v': learned, 'm': [int(t0.timestamp()), room0, target]}}
    w.set('select.t_schedule_group', 'Schedule 1', when=t0 - dt.timedelta(hours=1))
    w.set('sensor.t_hvac_action', 'heating', when=t0)
    for t, cur, hvac, tgt in rows[i + 1:]:
        w.now = t
        w.set('sensor.t_hvac_action', hvac)
        w.set('climate.t', 'heat', {'current_temperature': cur, 'temperature': tgt, 'hvac_action': hvac}, force_update=True)
        timer_on = drop is None or t < drop
        tv = w.bp['trigger_variables']
        ctx = dict(state=state, learning=learning, heat_within=tv['heat_within'], start_headroom=tv['start_headroom'],
                   hvac_action_sensor='sensor.t_hvac_action', climate_entity='climate.t', room_temp=cur,
                   schedule_group='select.t_schedule_group', period_entities=[], override_state='sensor.t_override_mode',
                   plan={'until': int(drop.timestamp()) if drop else 0, 'cancelled': False, 'temp': target,
                         'applied': int(t0.timestamp())},
                   plan_today=True, exit_pressed_at=0, override_running=timer_on, on_schedule=True,
                   routine_timer_running=timer_on, high_threshold=0.2)
        state = w.render(template, ctx)
        if 'm' not in state['learn']:
            break
    return state['learn'].get('v')


def test_real_mornings_learn_what_the_rules_say():
    data = load()
    for key, (before, after) in EXPECTED.items():
        got = replay(data[key], before)
        assert got == after, (key, got, after)


# Each morning on its own, from no learned values: the morning's own dead time,
# response and headroom. Checked against an independent fit of the reports
# (first report; the first report at or above halfway, when it comes between;
# and the first report at or above the target, or the highest report when the
# warm-up was cut short). With no report between, the headroom is the
# starting 3 C.
EACH = {
    ('2026-11-02', 'upstairs'): (8.1, 135.6, 8.0),
    ('2026-11-02', 'downstairs'): (7.1, 101.6, 8.0),
    ('2026-11-03', 'upstairs'): (8.0, 13.2, 1.15),
    ('2026-11-03', 'downstairs'): (8.0, 27.3, 3.0),
    ('2026-11-04', 'upstairs'): (10.9, 38.9, 3.0),
    ('2026-11-04', 'downstairs'): (6.1, 42.7, 3.0),
    ('2026-11-05', 'upstairs'): (9.8, 9.6, 1.15),
    ('2026-11-05', 'downstairs'): (3.7, 47.1, 3.0),
    ('2026-11-06', 'upstairs'): (12.1, 15.6, 1.45),
    ('2026-11-06', 'downstairs'): (4.4, 102.0, 7.95),
    ('2026-11-07', 'upstairs'): (8.2, 60.0, 2.65),
    ('2026-11-07', 'downstairs'): (7.0, 114.9, 8.0),
    ('2026-11-08', 'upstairs'): (5.1, 28.2, 1.95),
    ('2026-11-08', 'downstairs'): (8.2, 21.3, 2.85),
    ('2026-11-09', 'upstairs'): (6.1, 43.1, 2.15),
    ('2026-11-09', 'downstairs'): (7.7, 25.4, 2.7),
    # 04:00 alarm, about 4 C outside: upstairs stalled at 19.9 with a 21 target.
    ('2026-11-10', 'upstairs'): (2.7, 126.8, 3.0),
    ('2026-11-10', 'downstairs'): (12.2, 6.8, 1.15),
    ('2026-11-11', 'upstairs'): (8.6, 11.3, 1.15),
    ('2026-11-11', 'downstairs'): (11.2, 24.0, 3.0),
    ('2026-11-12', 'upstairs'): (10.0, 66.1, 3.0),
    ('2026-11-12', 'downstairs'): (8.7, 17.2, 2.15),
    # The automation was stuck: the thermostat's own period 2 started both rooms
    # at 07:00, with about -2 C outside. Downstairs aimed for 21, not the
    # routine's usual 20, and its climb above 20 slowed sharply. Upstairs was
    # cut short at 07:30.
    ('2026-11-13', 'upstairs'): (7.7, 48.1, 3.0),
    ('2026-11-13', 'downstairs'): (9.4, 36.5, 3.2),
    # About -1.5 C outside. With both rooms heating, upstairs fell back and
    # downstairs levelled off below its target until it dropped at 08:00.
    ('2026-11-14', 'upstairs'): (4.8, 124.2, 3.0),
    ('2026-11-14', 'downstairs'): (9.0, 20.5, 2.05),
}


def test_each_real_morning_measures_what_its_reports_show():
    data = load()
    for key, own in EACH.items():
        got = replay(data[key], [0, 0, 0, 0])
        assert got and got[0] == 1.0 and got[1:] == list(own), (key, got, own)
