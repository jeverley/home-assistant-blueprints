"""The setpoint step: when a new target is sent to the dehumidifier."""
from sim import CURRENT, DEHUMIDIFIER, TARGET, Automation, setup


def test_small_change_is_held():
    # 1% below the setpoint, with the reading well above both, is under the
    # default minimum of 2%, so nothing is sent.
    a = setup(setpoint=63, target=62, reading=66, turn_off_below_target=True, deadband=2)
    assert a.run() is None
    assert a.attrs[DEHUMIDIFIER]['humidity'] == 63


def test_change_of_the_minimum_is_sent():
    a = setup(setpoint=63, target=61, reading=66, turn_off_below_target=True, deadband=2)
    assert a.run() == 61


def test_change_upwards_is_sent_the_same():
    a = setup(setpoint=60, target=62, reading=66)
    assert a.run() == 62


def test_held_change_is_sent_once_the_target_moves_far_enough():
    a = setup(setpoint=63, target=62, reading=67)
    assert a.run() is None
    a.set(TARGET, '61')
    assert a.run() == 61
    assert a.writes == [61]


def test_small_change_across_the_reading_is_sent():
    # The device dehumidifies while its reading is at or above its setpoint.
    # At 62% it rests against a setpoint of 63 but should run against a
    # target of 62, so the 1% change is sent.
    a = setup(setpoint=63, target=62, reading=62, turn_off_below_target=True, deadband=2)
    assert a.run() == 62


def test_small_change_up_across_the_reading_is_sent():
    # The other way round: running against 61 at a reading of 61, it should
    # rest against a target of 62.
    a = setup(setpoint=61, target=62, reading=61)
    assert a.run() == 62


def test_small_change_on_the_same_side_of_the_reading_is_held():
    # Both 61 and 62 are below a reading of 64, so the device runs either way.
    a = setup(setpoint=61, target=62, reading=64)
    assert a.run() is None


def test_zero_minimum_sends_every_change():
    a = setup(setpoint=63, target=62, reading=66, setpoint_min_change=0)
    assert a.run() == 62


def test_larger_minimum():
    a = setup(setpoint=63, target=61, reading=67, setpoint_min_change=3)
    assert a.run() is None
    a.set(TARGET, '60')
    assert a.run() == 60


def test_same_target_sends_nothing():
    a = setup(setpoint=60, target=60, reading=66, setpoint_min_change=0)
    assert a.run() is None


def test_no_update_while_dry_with_turn_off_below_target():
    # Unchanged from before the minimum: running with a deadband of 2, a
    # reading of 58 is below 63 - 2, so the setpoint is left alone even for a
    # 5% change.
    a = setup(setpoint=58, target=63, reading=58, turn_off_below_target=True, deadband=2)
    assert a.run() is None


def test_update_while_dry_with_turn_off_below_target_off():
    a = setup(setpoint=58, target=63, reading=50, turn_off_below_target=False)
    assert a.run() == 63


def test_without_a_target_sensor_nothing_is_sent():
    a = Automation({'dehumidifier': DEHUMIDIFIER})
    a.set(DEHUMIDIFIER, 'on', humidity=55, current_humidity=65)
    assert a.run() is None


def test_unavailable_target_sends_nothing():
    a = setup(setpoint=60, target=60, reading=66)
    a.set(TARGET, 'unavailable')
    assert a.run() is None


def test_crossing_uses_the_device_reading_not_the_current_sensor():
    # The device decides from its own reading of 62, which sits between the
    # setpoint of 63 and the target of 62, so the change is sent although the
    # independent sensor at 70 is above both.
    a = setup(setpoint=63, target=62, reading=62, current_humidity_sensor=CURRENT)
    a.set(CURRENT, '70')
    assert a.run() == 62


def test_current_sensor_still_drives_the_dry_rule():
    # The dry rule reads the independent sensor: 55 is below 63 - 2, so
    # nothing is sent while running, although the device reads 66.
    a = setup(setpoint=58, target=63, reading=66, turn_off_below_target=True, deadband=2,
              current_humidity_sensor=CURRENT)
    a.set(CURRENT, '55')
    assert a.run() is None


def test_oscillating_target_with_the_default_minimum():
    # A target flicking around while the room stays at 67%, so no change
    # crosses the reading. Starting from 65, with a minimum of 2:
    # 64 held (1), 66 held (1 from 65), 63 sent, 64 held, 62 held (1 from
    # 63), 61 sent, 63 sent, 64 held, 65 sent.
    a = setup(setpoint=65, target=65, reading=67)
    for target in (64, 66, 63, 64, 62, 61, 63, 64, 65):
        a.set(TARGET, str(target))
        a.run()
    assert a.writes == [63, 61, 63, 65]


def test_oscillating_target_with_no_minimum():
    a = setup(setpoint=65, target=65, reading=67, setpoint_min_change=0)
    for target in (64, 66, 63, 64, 62, 61, 63, 64, 65):
        a.set(TARGET, str(target))
        a.run()
    assert a.writes == [64, 66, 63, 64, 62, 61, 63, 64, 65]


# --- Small change settle time ------------------------------------------------

def test_small_change_is_sent_once_the_target_has_settled():
    # Held at first, then sent on the run 15 minutes after the target last
    # changed (the settle trigger's run, by default).
    a = setup(setpoint=63, target=63, reading=66)
    a.set(TARGET, '62')
    assert a.run() is None
    a.advance(minutes=14, seconds=59)
    assert a.run() is None
    a.advance(seconds=1)
    assert a.run() == 62


def test_target_that_moves_again_restarts_the_settle_time():
    a = setup(setpoint=63, target=63, reading=66)
    a.set(TARGET, '62')
    a.advance(minutes=10)
    a.set(TARGET, '64')
    assert a.run() is None
    a.advance(minutes=10)
    # 20 minutes since the first move, but only 10 since the target became 64.
    assert a.run() is None
    a.advance(minutes=5)
    assert a.run() == 64


def test_attribute_change_does_not_restart_the_settle_time():
    # A statistics sensor updates its attributes without changing its state,
    # which leaves last_changed alone.
    a = setup(setpoint=63, target=63, reading=66)
    a.set(TARGET, '62')
    a.advance(minutes=10)
    a.set(TARGET, '62', age_coverage_ratio=0.5)
    a.advance(minutes=5)
    assert a.run() == 62


def test_any_run_after_settling_sends_the_change():
    # The condition reads the target's last change, so a run started by
    # something else 40 minutes later still sends it.
    a = setup(setpoint=63, target=63, reading=66)
    a.set(TARGET, '62')
    a.advance(minutes=40)
    assert a.run() == 62


def test_longer_settle_time():
    a = setup(setpoint=63, target=63, reading=66, setpoint_settle_time={'hours': 1})
    a.set(TARGET, '62')
    a.advance(minutes=59)
    assert a.run() is None
    a.advance(minutes=1)
    assert a.run() == 62


def test_zero_settle_time_turns_the_fallback_off():
    a = setup(setpoint=63, target=63, reading=66,
              setpoint_settle_time={'hours': 0, 'minutes': 0, 'seconds': 0})
    a.set(TARGET, '62')
    a.advance(minutes=600)
    assert a.run() is None


def test_settled_change_still_respects_the_dry_rule():
    # Running with a deadband of 2, a reading of 59 is below 62 - 2, so the
    # settled 1% change is not sent.
    a = setup(setpoint=61, target=61, reading=59, turn_off_below_target=True, deadband=2)
    a.set(TARGET, '62')
    a.advance(minutes=20)
    assert a.run() is None


def test_settled_target_already_matching_sends_nothing():
    a = setup(setpoint=62, target=62, reading=66)
    a.advance(minutes=20)
    assert a.run() is None


def test_oscillating_target_settles_on_its_last_value():
    # The oscillation from the default minimum test, a minute apart, then the
    # target rests at 64 with the setpoint at 65: held until 15 minutes after
    # it became 64.
    a = setup(setpoint=65, target=65, reading=67)
    for target in (64, 66, 63, 64, 62, 61, 63, 64):
        a.set(TARGET, str(target))
        a.run()
        a.advance(minutes=1)
    assert a.writes == [63, 61, 63]
    # The automation runs again when the settle trigger fires.
    a.advance(minutes=13)
    assert a.run() is None
    a.advance(minutes=1)
    assert a.run() == 64
    assert a.writes == [63, 61, 63, 64]


# --- Setpoint out of date for the settle time --------------------------------

def test_stale_trigger_is_true_while_the_setpoint_is_out_of_date():
    a = setup(setpoint=63, target=63, reading=66)
    assert not a.trigger_true('setpoint_stale')
    a.set(TARGET, '62')
    assert a.trigger_true('setpoint_stale')
    # Wobbling within the minimum keeps it true, so its timer is not restarted.
    a.set(TARGET, '61')
    assert a.trigger_true('setpoint_stale')
    a.set(TARGET, '62')
    assert a.trigger_true('setpoint_stale')
    a.set(TARGET, '63')
    assert not a.trigger_true('setpoint_stale')


def test_stale_trigger_is_false_once_the_setpoint_is_sent():
    a = setup(setpoint=63, target=63, reading=66)
    a.set(TARGET, '62')
    assert a.run('setpoint_stale') == 62
    assert not a.trigger_true('setpoint_stale')


def test_stale_trigger_is_false_with_an_unavailable_target():
    a = setup(setpoint=63, target=63, reading=66)
    a.set(TARGET, 'unavailable')
    assert not a.trigger_true('setpoint_stale')


def test_wobbling_target_is_sent_by_the_stale_trigger():
    # The target moves every 5 minutes within the 3% minimum, on the same
    # side of the reading, so it never holds still for 15 minutes. The stale
    # trigger's run sends whatever the target is then.
    a = setup(setpoint=63, target=63, reading=66, setpoint_min_change=3)
    for value in ('62', '61', '62'):
        a.set(TARGET, value)
        assert a.run() is None
        a.advance(minutes=5)
    a.set(TARGET, '61')
    assert a.run() is None
    assert a.run('setpoint_stale') == 61


def test_stale_trigger_still_respects_the_dry_rule():
    # Running with a deadband of 2, a reading of 59 is below 62 - 2.
    a = setup(setpoint=61, target=61, reading=59, turn_off_below_target=True, deadband=2)
    a.set(TARGET, '62')
    assert a.run('setpoint_stale') is None


def test_stale_trigger_with_a_matching_setpoint_sends_nothing():
    a = setup(setpoint=62, target=62, reading=66)
    assert a.run('setpoint_stale') is None


def test_other_triggers_do_not_count_as_stale():
    a = setup(setpoint=63, target=63, reading=66)
    a.set(TARGET, '62')
    assert a.run('startup') is None
    assert a.run('recheck_interval') is None
