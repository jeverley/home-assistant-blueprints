"""Learning the warm-up time: when a measurement starts, how it ends, and what
is learned. Each test runs a morning in the simulator and checks the result."""
import json
from math import exp, log

from sim import World, T, house

# Weight, dead time (min), response (min), headroom (C): 8 minutes plus 15
# minutes per degree for a 2 C rise, close to it for other rises.
LEARNED = [2.0, 8.0, 104.3, 8.0]


def forget(w):
    """Count no earlier morning when this one is learned, so the learned
    values are the morning's own, while it still starts on LEARNED."""
    w.bp['variables']['learning']['memory'] = 0
    return w


def morning(room=19.0, alarm=T(7, 0), until=T(7, 50), learned=LEARNED, events=None, forget_before=False, **kw):
    """An alarm morning from 04:00. events: {(h, m): f(world)} applied before
    that minute's triggers are checked. forget_before: learn the morning's own
    values (see forget)."""
    w = house(room=room, alarm=alarm, learned=learned, **kw)
    if forget_before:
        forget(w)

    def hook(w):
        f = (events or {}).get((w.now.hour, w.now.minute))
        if f:
            f(w)
    w.advance(until, on_minute=hook)
    return w


def close(a, b, tol):
    return abs(a - b) <= tol


def own(v):
    """The morning's own dead time, response and headroom, from a morning run
    with forget_before=True."""
    assert v[0] <= 1, v
    return v[1:]


def blend(before, mine, q):
    """The learned values after a morning, worked out in plain Python: the
    weights, then the learned curve's and the morning's rises averaged at the
    dead time plus 0.2, 0.8 and 2 responses, and the curve refitted through
    them (headrooms in 0.05 steps, then 0.01 around the best)."""
    w0 = before[0] * 0.8
    w1 = w0 + q
    share = q / w1
    a = before[1:]
    nv = [x + (y - x) * share for x, y in zip(a, mine)]

    def rise(p, t):
        return p[2] * (1 - exp(-(t - p[0]) / p[1])) if t > p[0] else 0

    def fit(pts, hs, best=None):
        top = max(r for _, r in pts)
        for h in hs:
            if not top + 1e-6 < h <= 8:
                continue
            xs = [log(h / (h - r)) for _, r in pts]
            ts = [t for t, _ in pts]
            mx, mt = sum(xs) / 3, sum(ts) / 3
            sxx = sum((x - mx) ** 2 for x in xs)
            tau = sum((x - mx) * (t - mt) for x, t in zip(xs, ts)) / sxx if sxx > 0 else 0
            d = mt - tau * mx
            if d < 0:
                tau, d = sum(x * t for x, t in zip(xs, ts)) / sum(x * x for x in xs), 0
            e = sum((d + tau * x - t) ** 2 for x, t in zip(xs, ts))
            if tau > 0 and (best is None or e < best[0] - 1e-6):
                best = (e, d, tau, h)
        return best
    if w0 > 0:
        ts = [nv[0] + nv[1] * k for k in (0.2, 0.8, 2)]
        pts = [(t, rise(a, t) + (rise(mine, t) - rise(a, t)) * share) for t in ts]
        best = fit(pts, [k * 0.05 for k in range(1, 161)])
        if best:
            best = fit(pts, [best[3] + k * 0.01 for k in range(-4, 5)], best)
            nv = [min(best[1], 120), min(max(best[2], 3), 300), min(max(best[3], 0.3), 8)]
    return [round(w1, 2), round(nv[0], 1), round(nv[1], 1), round(nv[2], 2)]


def lead(p, rise):
    """Minutes to warm by rise on the curve p: [dead time, response, headroom]."""
    return p[0] + p[1] * log(p[2] / (p[2] - rise))


def test_normal_morning_ends_at_the_target_and_learns_the_true_warm_up():
    w = morning(room=19.0, forget_before=True)
    v = w.learned()
    assert v[0] == 1.0, v
    # The room warms at 15 min/C after an 8 minute lag. A straight line fits
    # the curve with the largest headroom, which bends a little: the
    # morning's own curve should give about 23 minutes for 1 C and 38 for 2.
    p = own(v)
    assert close(lead(p, 1), 23, 2.5) and close(lead(p, 2), 38, 1.5), (v, p)
    assert w.measuring() is None


def test_a_room_that_levels_off_learns_its_curve():
    # The room starts at 4 C/h and levels off 3 C above where it started,
    # after an 8 minute lag: a response of 45 minutes and a headroom of 3. In
    # whole minutes that is about 7 + 44.5 x ln 3 = 56 minutes for a 2 C rise,
    # where the straight line learned before would have said 38.
    w = morning(room=19.0, headroom=3.0, until=T(8, 0), forget_before=True)
    p = own(w.learned())
    assert w.learned()[0] == 1.0 and w.measuring() is None, w.helper()
    assert close(p[2], 3.0, 0.3), p
    assert close(lead(p, 2), 56, 3) and close(lead(p, 1), 25, 2), p


def test_the_morning_reaches_the_target_by_the_alarm():
    reached = {}

    def watch(w):
        if 'at' not in reached and w.room['temp'] >= 21.0:
            reached['at'] = w.now
    w = house(room=19.0, alarm=T(7, 0), learned=[3.0, 8.0, 104.3, 8.0])
    w.advance(T(7, 30), on_minute=watch)
    assert T(6, 57) <= reached['at'] <= T(7, 2), reached


def test_a_dip_in_the_reading_is_ignored():
    def dip(w):
        w.set_room(w.room['temp'] - 0.3)

    def back(w):
        w.set_room(w.room['temp'] + 0.3)
    plain = morning(room=19.0, forget_before=True).learned()
    dipped = morning(room=19.0, forget_before=True, events={(6, 40): dip, (6, 41): back}).learned()
    # The dip moves when the later reports come, so the fit moves a little,
    # but the warm-up learned is the same.
    assert dipped[0] == plain[0] and close(lead(own(dipped), 2), lead(own(plain), 2), 1), (plain, dipped)


def test_cut_short_by_our_timer_ends_at_the_highest_report_not_a_later_fall():
    # A slow room (2 C/h) that peaks, then falls 0.3 and stalls, before our
    # Timer hands over to the cooler period 3 at 07:30.
    def fall(w):
        w.room['rate'] = 0.0
        w.set_room(w.room['temp'] - 0.3)
    w = morning(room=18.6, rate=2.0, until=T(8, 10), events={(7, 16): fall}, forget_before=True)
    v = w.learned()
    # 2 C/h is 30 min/C: 8 + 45 = 53 minutes for 1.5 C. Measured to the fall
    # it would be far slower.
    p = own(v)
    assert close(lead(p, 1.5), 53, 3), (v, p)


def test_high_threshold_zero_ends_at_the_stop_point():
    w = morning(room=19.0, forget_before=True)
    w2 = forget(house(room=19.0, alarm=T(7, 0), learned=LEARNED, high_threshold=0))
    w2.advance(T(7, 50))
    assert w2.learned() and w2.learned()[0] == 1.0, w2.learned()
    assert close(lead(own(w2.learned()), 2), lead(own(w.learned()), 2), 1.5), (w.learned(), w2.learned())


def test_an_idle_well_below_the_stop_point_is_dropped():
    # An open window keeps the thermostat off.
    w = morning(room=19.0, events={(6, 47): lambda w: w.thermostat_stops()})
    assert w.learned() == LEARNED, w.learned()
    assert w.measuring() is None


def test_a_rise_of_only_0_3_is_not_measured():
    w = morning(room=20.7, until=T(7, 10))
    assert w.learned() == LEARNED
    assert not any(r['id'] == 'warming' for r in w.runs)


def test_a_target_changed_by_hand_during_our_timer_is_dropped():
    for value in (22, 20):
        def hand(w, value=value):
            w.set('number.t_override_target_temperature', str(value))
            w.refresh()
        w = morning(room=19.0, events={(6, 45): hand})
        assert w.learned() == LEARNED, (value, w.learned())


def test_a_thermostat_that_does_not_heat_is_dropped_after_two_minutes():
    # Strict hysteresis firmware: applying our Timer with the room inside the
    # band (above 21 - 0.6) does not start the heating.
    w = morning(room=20.5, fresh_on_apply=False, until=T(7, 0), inputs={'warm_on_time_enabled': True})
    starts = [r for r in w.runs if r['id'] == 'early-alarm']
    assert starts, 'the morning should start'
    assert w.measuring() is None and w.learned() == LEARNED
    drop = [r for r in w.runs if r['id'] == 'warming' and r['time'] > starts[0]['time']]
    assert drop and (drop[0]['time'] - starts[0]['time']).total_seconds() <= 180, drop[:1]


def test_the_first_morning_uses_the_starting_values_and_the_second_its_own():
    w = morning(room=19.0, learned=None, until=T(7, 50))
    first = w.learned()
    assert first and first[0] == 1.0, first
    start = next(r for r in w.runs if r['id'] == 'early-alarm' and any('override_apply' in c for c in r['calls']))
    # Starting values: 10 + 35 x ln(3 / (3 - 2)) = 48 minutes before 07:00.
    assert start['time'] == T(6, 12), start['time']


def test_a_small_rise_counts_in_proportion():
    # A 0.6 C rise counts 0.6 of a morning: the weight goes from 2.0 to
    # 2.0 x 0.8 + 0.6 = 2.2, and each value moves 0.6 / 2.2 of the way to
    # this morning's own.
    w = morning(room=20.4, until=T(7, 30))
    v = w.learned()
    assert v[0] == 2.2 and w.measuring() is None, w.helper()
    full = morning(room=19.0).learned()
    assert full[0] == 2.6, full


def test_a_wobble_just_above_the_start_is_not_the_first_report():
    # The reading wobbles 0.1 above the start a minute into the Timer, before
    # the room warms: the first report is the first at least 0.2 above it.
    seen = {}

    def note(w):
        m = w.measuring()
        if w.now == T(6, 23) and m:
            w.set_room(w.room['temp'] + 0.1)
        if w.now == T(6, 24) and m:
            w.set_room(w.room['temp'] - 0.1)
        if m and len(m) == 9 and 'first' not in seen:
            seen['first'] = m[3:5]
    w = house(room=19.0, alarm=T(7, 0), learned=LEARNED)
    w.advance(T(7, 30), on_minute=note)
    assert seen['first'][1] == 19.2 and seen['first'][0] >= 8 * 60, seen


def test_the_middle_report_is_taken_70_percent_of_the_way():
    # From 19.0 to 21.0, 70% of the way is 20.4: the middle report is the
    # first one at or above it, after the first report.
    seen = {}

    def note(w):
        m = w.measuring()
        if m and len(m) == 9:
            seen['m'] = m
    w = house(room=19.0, alarm=T(7, 0), learned=LEARNED)
    w.advance(T(7, 30), on_minute=note)
    m = seen['m']
    assert m[8] == 20.4 and m[7] > m[3], m


def test_the_helper_stays_within_255_characters():
    # Mid warm-up from a cold room, with a morning plan, its day noted and
    # all three reports: with furthest points for two people away added, it
    # still fits, so the measurement is not dropped to make room.
    w = morning(room=17.0, until=T(6, 30))
    h = w.helper()
    assert len(h['l'].get('m', [])) == 9 and 'd' in h and h.get('r'), h
    h['g'] = [9999, 9999]
    assert len(json.dumps(h, separators=(',', ':'))) <= 255, (len(json.dumps(h, separators=(',', ':'))), h)


def test_a_measurement_left_by_an_older_version_is_dropped():
    # A measurement in an older form (7 numbers) is dropped rather than left
    # to block learning, keeping what was learned.
    w = house(room=19.0, learned=LEARNED)
    h = w.helper()
    ts = int(w.now.timestamp())
    h['l']['m'] = [ts, 19.0, 21.0, ts + 600, 19.3, ts + 1200, 20.1]
    w.set('input_text.state', json.dumps(h, separators=(',', ':')))
    w.run('catch-up')
    assert w.measuring() is None and w.learned() == LEARNED, w.helper()


def test_a_target_report_that_arrives_with_the_idle_confirms_the_stop_point():
    # High threshold 0.5: the first report at or above 21 comes in the same
    # minute as the idle, so the stop point (21.5 at the idle) is the end.
    w = house(room=19.0, alarm=T(7, 0), learned=LEARNED, high_threshold=0.5)
    # At 06:56, clear of period 2's start, with the latest report 20.7.
    w.advance(T(7, 40), on_minute=lambda w: w.thermostat_stops(temp=21.5) if w.now == T(6, 56) else None)
    assert w.learned()[0] == 2.6 and w.measuring() is None, w.helper()


def test_an_idle_handled_after_our_timer_drops_still_ends_at_the_stop_point():
    # High threshold 0: the thermostat stops at 21.0 about 06:42, with the
    # latest report recorded 20.9. The 21.0 report that comes with the idle
    # and the Warmed up run are both held up until our Timer hands over to
    # period 3 at 06:50.
    sched = {'Schedule 1': [('00:00', 16), ('06:30', 21), ('06:50', 20), ('22:30', 16)],
             'Schedule 2': [('00:00', 16), ('06:30', 19), ('06:50', 18), ('22:30', 16)],
             'Schedule 3': [('00:00', 12)]}
    w = forget(house(room=19.0, alarm=T(6, 20), learned=LEARNED, high_threshold=0, schedules=sched, rate=3.5))
    w.hold_trigger('warmed')
    seen = {}

    def note(w):
        if w.measuring():
            seen['m'] = w.measuring()
            if len(seen['m']) == 9 and seen['m'][6] >= 20.9:
                w.hold_trigger('warming')
        elif 'm' in seen and 'idle' not in seen and w.states['sensor.t_hvac_action'].state == 'idle':
            seen['idle'] = w.states['sensor.t_hvac_action'].last_changed.timestamp()
    w.advance(T(7, 10), on_minute=note)
    m = seen['m']
    # Ended at the stop point (21.0) at the idle, not at the latest report:
    # the morning's curve passes through it.
    p = own(w.learned())
    assert close(lead(p, 21.0 - m[1]), (seen['idle'] - m[0]) / 60, 1.5), (w.helper(), m, p)


def test_a_later_top_up_idle_is_not_taken_for_the_stop_point():
    # High threshold 0. The warm-up's own idle was missed. Its latest report
    # is 20.9 at 06:30 (within 0.15 of the 21.0 stop point); an idle 46
    # minutes later belongs to a later top-up, so the measurement is dropped
    # rather than ended at the stop point then. Within 30 minutes it would
    # count.
    for idle_at, counted in ((T(7, 16), False), (T(6, 50), True)):
        w = World(room=20.9, start=T(5, 50), inputs={'getting_up_enabled': False, 'bedtime_enabled': False})
        w.set('number.t_heating_high_threshold', '0')
        w.seed(learned=LEARNED, measuring=(T(5, 50), 19.0, 21.0, (T(6, 0), 19.3), (T(6, 30), 20.9)))
        w.set('sensor.t_hvac_action', 'heating', when=T(5, 50))
        w.now = idle_at
        w.set('sensor.t_hvac_action', 'idle')
        w.run('warmed')
        assert (w.learned() != LEARNED) == counted, (idle_at, w.helper())
        assert w.measuring() is None


def test_an_idle_more_than_a_reporting_step_below_the_stop_point_is_dropped():
    # High threshold 0, so the stop point is the 21.0 target. The thermostat
    # reports every 0.1 C, so an idle with the latest report 20.8 did not
    # come from reaching the stop point, and it is dropped. 20.9 counts.
    for latest, counted in ((20.8, False), (20.9, True)):
        w = World(room=latest, start=T(5, 50), inputs={'getting_up_enabled': False, 'bedtime_enabled': False})
        w.set('number.t_heating_high_threshold', '0')
        w.seed(learned=LEARNED, measuring=(T(5, 50), 19.0, 21.0, (T(6, 0), 19.3), (T(6, 30), latest)))
        w.set('sensor.t_hvac_action', 'heating', when=T(5, 50))
        w.now = T(6, 32)
        w.set('sensor.t_hvac_action', 'idle')
        w.run('warmed')
        assert (w.learned() != LEARNED) == counted, (latest, w.helper())
        assert w.measuring() is None


def test_a_later_periods_early_start_raising_the_target_ends_the_measurement():
    sched = {'Schedule 1': [('00:00', 15), ('06:30', 20), ('08:00', 21), ('22:30', 15)],
             'Schedule 2': [('00:00', 15), ('06:30', 19), ('08:00', 20), ('22:30', 15)],
             'Schedule 3': [('00:00', 12)]}
    w = house(room=16.0, rate=1.5, schedules=sched)
    w.advance(T(8, 0))
    v = w.learned()
    # 40 min/C after an 8 minute lag: 128 minutes for 3 C, give or take the
    # bend of the largest headroom.
    assert v and v[0] == 1.0 and close(lead(v[1:], 3), 128, 12), w.helper()



def _timer_ended_then_idle(idle_at=T(7, 31, 25), before_idle=None):
    """Upstairs, 17 November: our Timer from 04:51 to 07:30 at 21, readings
    18.5 at 05:02 to 20.1 at 07:19, then an idle well below the 21.2 stop
    point. before_idle(w) changes something before the idle."""
    from test_routine import UP
    w = World(room=20.1, start=T(4, 51), schedules=UP, inputs={'getting_up_enabled': False, 'bedtime_enabled': False})
    w.set('button.t_override_apply', T(4, 51).isoformat())
    w.set('sensor.t_override_mode', 'Timer', when=T(4, 51))
    w.seed(learned=LEARNED, measuring=(T(4, 51), 18.2, 21.0, (T(5, 2), 18.5), (T(7, 19), 20.1)))
    w.set('sensor.t_hvac_action', 'heating', when=T(4, 51))
    # Our Timer ends at 07:30 and the routine clears its plan, as it does.
    w.now = T(7, 30)
    w.set('sensor.t_override_mode', 'Idle')
    w.refresh()
    if before_idle:
        before_idle(w)
    w.now = idle_at
    w.set('sensor.t_hvac_action', 'idle')
    w.now = max(idle_at, T(7, 31, 25))
    w.run('warmed')
    return w


def test_an_idle_after_our_timer_ends_with_the_target_dropped_counts():
    # The run at 07:30 read the old target, so the measurement went on. The
    # idle came 85 s later: the target had dropped as our Timer ended, so it
    # was cut short and ends at the highest report rather than being dropped.
    w = _timer_ended_then_idle()
    assert w.states['climate.t'].attributes['temperature'] == 20.0
    v = w.learned()
    assert w.measuring() is None and v[0] == 2.6, w.helper()
    # 0.3 C at 05:02 and 1.9 C at 07:19, with no report between: with the
    # learned 8 C headroom that needs a response of 588 minutes, capped at
    # 300, and no dead time. That curve is averaged with the learned one.
    assert v == blend(LEARNED, [0, 300, 8.0], 1.0), (v, blend(LEARNED, [0, 300, 8.0], 1.0))


def test_a_target_lowered_by_hand_after_our_timer_is_not_counted():
    def hand(w):
        w.set('sensor.t_device_work_mode_state', 'Temporary_Manual')
        w.set('number.t_override_target_temperature', '18')
    w = _timer_ended_then_idle(before_idle=hand)
    assert w.learned() == LEARNED and w.measuring() is None, w.helper()


def test_turning_the_thermostat_off_is_not_counted():
    w = _timer_ended_then_idle(before_idle=lambda w: w.set_work_mode('Off'))
    assert w.learned() == LEARNED and w.measuring() is None, w.helper()


def test_an_idle_before_our_timer_ended_is_not_counted():
    # The thermostat went idle at 07:24 for another reason, and the run that
    # read it came after our Timer ended at 07:30.
    w = _timer_ended_then_idle(idle_at=T(7, 24))
    assert w.learned() == LEARNED and w.measuring() is None, w.helper()
