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

# (date, room): (learned before, learned after), on the current rules. Each
# after was worked out in plain Python: the morning's own curve fitted to its
# reports, then averaged with the one before as curves (their rises averaged
# at the dead time plus 0.2, 0.8 and 2 responses, and the curve refitted).
EXPECTED = {
    ('2026-11-07', 'upstairs'): ([3.36, 8.0, 60.0, 2.5], [3.69, 8.2, 56.8, 2.44]),
    ('2026-11-07', 'downstairs'): ([3.36, 6.0, 40.0, 4.0], [3.69, 6.4, 36.8, 3.58]),
    ('2026-11-08', 'upstairs'): ([3.69, 8.2, 56.8, 2.44], [3.95, 7.4, 48.4, 2.31]),
    ('2026-11-08', 'downstairs'): ([3.69, 6.4, 36.8, 3.58], [3.95, 6.6, 46.6, 4.49]),
    # Peaked at 20.8, fell to 20.6 before the Timer ended: measured to the peak.
    ('2026-11-09', 'upstairs'): ([3.95, 7.4, 48.4, 2.31], [4.16, 7.3, 39.2, 2.04]),
    ('2026-11-09', 'downstairs'): ([3.95, 6.6, 46.6, 4.49], [4.16, 6.5, 56.4, 5.12]),
    # A 0.6 C rise whose reports fit an almost straight curve (headroom 7.95,
    # response 190). Averaged as curves it moves the headroom to 2.48 and the
    # response to 52.7; averaging each value on its own would have given
    # 2.94 and 62.2, a curve that neither morning showed.
    ('2026-12-06', 'upstairs'): ([4.16, 7.3, 39.2, 2.04], [3.93, 5.9, 52.7, 2.48]),
    # The first two mornings learned live on these rules, from the values the
    # helper held: the replay gives what Home Assistant stored.
    ('2026-12-07', 'downstairs'): ([4.48, 7.2, 56.3, 4.79], [4.18, 7.2, 60.4, 5.2]),
    ('2026-12-08', 'downstairs'): ([4.18, 7.2, 60.4, 5.2], [4.24, 6.5, 69.0, 5.63]),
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
    # The target can be raised a moment before the heating starts, so compare
    # with the lowest target just before.
    base = min(r[3] for r in rows[max(0, i - 3):i] or [rows[i - 1]])
    j = next(k for k in range(i, len(rows)) if rows[k][3] > base)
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
                   first_rise=tv.get('first_rise', 0.15),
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


# Each morning on its own, from no learned values: the morning's weight (its
# rise, up to 1 C), dead time, response and headroom. Checked against an
# independent fit of the reports (the first report at least 0.2 above the
# start; the first report at or above 70% of the way to the target, when it
# comes between; and the first report at or above the target, or the highest
# report when the warm-up was cut short).
# With no report between, the headroom is the starting 3 C.
EACH = {
    ('2026-11-02', 'upstairs'): (0.7, 11.5, 32.2, 3.0),
    ('2026-11-02', 'downstairs'): (0.9, 7.1, 101.6, 8.0),
    ('2026-11-03', 'upstairs'): (0.7, 5.7, 55.3, 3.0),
    ('2026-11-03', 'downstairs'): (0.6, 8.0, 27.3, 3.0),
    ('2026-11-04', 'upstairs'): (0.6, 10.9, 38.9, 3.0),
    ('2026-11-04', 'downstairs'): (0.6, 6.1, 42.7, 3.0),
    ('2026-11-05', 'upstairs'): (0.9, 9.8, 9.6, 1.15),
    ('2026-11-05', 'downstairs'): (0.5, 3.7, 47.1, 3.0),
    ('2026-11-06', 'upstairs'): (1.0, 11.0, 25.9, 1.8),
    ('2026-11-06', 'downstairs'): (0.9, 4.4, 102.0, 7.95),
    ('2026-11-07', 'upstairs'): (1.0, 8.7, 49.1, 2.3),
    ('2026-11-07', 'downstairs'): (1.0, 7.4, 28.4, 2.55),
    ('2026-11-08', 'upstairs'): (1.0, 7.0, 30.3, 2.1),
    ('2026-11-08', 'downstairs'): (1.0, 7.8, 75.1, 7.95),
    ('2026-11-09', 'upstairs'): (1.0, 8.2, 18.9, 1.5),
    ('2026-11-09', 'downstairs'): (1.0, 7.1, 97.0, 8.0),
    # 04:00 alarm, about 4 C outside: upstairs stalled at 19.9 with a 21 target.
    ('2026-11-10', 'upstairs'): (1.0, 2.7, 126.8, 3.0),
    ('2026-11-10', 'downstairs'): (0.9, 12.2, 6.8, 1.15),
    # Downstairs on 11 November is not measured: its first report at least 0.2
    # above the start was already the target.
    ('2026-11-11', 'upstairs'): (1.0, 3.0, 90.4, 3.0),
    ('2026-11-12', 'upstairs'): (0.8, 10.0, 66.1, 3.0),
    ('2026-11-12', 'downstairs'): (1.0, 7.9, 93.2, 8.0),
    # The automation was stuck: the thermostat's own period 2 started both rooms
    # at 07:00, with about -2 C outside. Downstairs aimed for 21, not the
    # routine's usual 20, and its climb above 20 slowed sharply. Upstairs was
    # cut short at 07:30.
    ('2026-11-13', 'upstairs'): (0.9, 7.7, 48.1, 3.0),
    ('2026-11-13', 'downstairs'): (1.0, 9.1, 45.0, 3.35),
    # About -1.5 C outside. With both rooms heating, upstairs fell back and
    # downstairs levelled off below its target until it dropped at 08:00.
    ('2026-11-14', 'upstairs'): (0.9, 4.8, 124.2, 3.0),
    ('2026-11-14', 'downstairs'): (1.0, 7.7, 20.8, 2.05),
    # Firmware 0x00001008, reporting every 0.1 C.
    ('2026-12-01', 'downstairs'): (0.4, 7.0, 87.9, 8.0),
    ('2026-12-01', 'upstairs'): (0.5, 9.3, 4.2, 0.55),
    ('2026-12-02', 'upstairs'): (0.6, 6.4, 188.5, 7.95),
    ('2026-12-03', 'downstairs'): (1.0, 4.6, 94.5, 8.0),
    ('2026-12-03', 'upstairs'): (1.0, 4.1, 30.9, 1.75),
    ('2026-12-04', 'downstairs'): (0.5, 8.4, 3.8, 0.6),
    ('2026-12-04', 'upstairs'): (1.0, 7.5, 42.3, 2.0),
    ('2026-12-06', 'downstairs'): (0.5, 6.9, 85.8, 8.0),
    ('2026-12-06', 'upstairs'): (0.6, 3.4, 190.0, 7.95),
    # Upstairs on 7 and 8 December is not measured: the room was already at
    # or within 0.1 of its 20 C target.
    ('2026-12-07', 'downstairs'): (0.6, 7.4, 83.0, 7.95),
    ('2026-12-08', 'downstairs'): (0.9, 3.7, 116.3, 8.0),
}


def test_each_real_morning_measures_what_its_reports_show():
    data = load()
    for key, own in EACH.items():
        got = replay(data[key], [0, 0, 0, 0])
        assert got == list(own), (key, got, own)


def test_a_morning_like_the_learned_curve_leaves_it_alone():
    # Each morning averaged into its own curve: only the weight changes.
    data = load()
    for key in EACH:
        own = replay(data[key], [0, 0, 0, 0])
        again = replay(data[key], [1.0] + own[1:])
        assert again == [round(0.8 + own[0], 2)] + own[1:], (key, own, again)


def test_a_room_already_at_its_target_learns_nothing():
    # Upstairs on 8 December rose 0.1 C to its 20 C target, and on 7 December
    # it was already above it and never heated.
    data = load()
    assert replay(data[('2026-12-08', 'upstairs')], [0, 0, 0, 0]) is None
