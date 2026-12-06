"""Presses and double presses."""
from sim import button, setup

ON = button('office', 'on')
LEFT = button('office', 'left')
RIGHT = button('office', 'right')


def test_press_runs_straight_away_without_a_virtual_double_press():
    w = setup()
    w.press(ON, 1000)
    w.run()
    assert w.timeline() == [(1000, 'on press')]


def test_single_press_waits_for_the_double_press_delay():
    w = setup(on_double_press_exposed=True, helper_double_press_delay=500)
    w.press(ON, 1000)
    w.run(until=1499)
    assert w.calls == [], 'the press ran before the delay was up'
    w.run()
    assert w.timeline() == [(1500, 'on press')]


def test_two_presses_within_the_delay_run_only_the_double_press():
    w = setup(on_double_press_exposed=True, helper_double_press_delay=500)
    w.press(ON, 1000)
    w.press(ON, 1300)
    w.run()
    assert w.timeline() == [(1300, 'on double')]


def test_second_press_one_millisecond_inside_the_delay_is_a_double_press():
    w = setup(on_double_press_exposed=True, helper_double_press_delay=500)
    w.press(ON, 1000)
    w.press(ON, 1499)
    w.run()
    assert w.timeline() == [(1499, 'on double')]


def test_two_presses_outside_the_delay_run_the_press_twice():
    # Two left presses 496 ms apart with the default 250 ms delay, as on the
    # office switch at 12:15:06 on 6 December 2026.
    w = setup(left_double_press_exposed=True)
    w.press(LEFT, 1000)
    w.press(LEFT, 1496)
    w.run()
    assert w.timeline() == [(1250, 'left press'), (1746, 'left press')]


def test_left_and_right_use_their_own_double_press_delay():
    w = setup(on_double_press_exposed=True, left_double_press_exposed=True,
              right_double_press_exposed=True,
              helper_double_press_delay=500, helper_double_press_left_right_delay=250)
    w.press(ON, 1000)
    w.press(ON, 1400)
    w.run()
    w.press(LEFT, 3000)
    w.press(LEFT, 3400)
    w.run()
    w.press(RIGHT, 5000)
    w.press(RIGHT, 5400)
    w.run()
    assert w.timeline() == [(1400, 'on double'), (3250, 'left press'), (3650, 'left press'),
                            (5250, 'right press'), (5650, 'right press')]


def test_each_button_has_its_own_virtual_double_press_setting():
    w = setup(left_double_press_exposed=True)
    w.press(RIGHT, 1000)
    w.press(RIGHT, 1100)
    w.run()
    assert w.timeline() == [(1000, 'right press'), (1100, 'right press')]


def test_first_press_ever_is_not_a_double_press():
    # Before its first event the entity's state is unknown, not a time.
    w = setup(on_double_press_exposed=True, helper_double_press_delay=500)
    assert w.states[ON]['state'] == 'unknown'
    w.press(ON, 0)
    w.run()
    assert w.timeline() == [(500, 'on press')]


def test_press_after_a_hold_is_not_a_double_press():
    w = setup(on_double_press_exposed=True, helper_double_press_delay=500,
              helper_hold_delay=1000, helper_max_loops=1)
    w.hold(ON, 1000, 300)
    w.press(ON, 1500)
    w.run()
    assert w.timeline() == [(1000, 'on hold'), (1300, 'on release'), (2000, 'on press')]


def test_a_third_quick_press_counts_as_another_double_press():
    # Each press is compared with the one before it, so a third press soon
    # after a double press runs the double press action again. The old ZHA
    # version treated it as a new first press, but telling the two apart
    # needs a record of past presses, which the event entity does not keep.
    w = setup(on_double_press_exposed=True, helper_double_press_delay=500)
    w.press(ON, 1000)
    w.press(ON, 1200)
    w.press(ON, 1400)
    w.run()
    assert w.timeline() == [(1200, 'on double'), (1400, 'on double')]


def test_double_press_reported_by_the_remote_runs_straight_away():
    # SOMRIG reports double presses itself, so the virtual double press stays off.
    w = setup()
    w.multi_press(ON, 1000, count=2)
    w.run()
    assert w.timeline() == [(1000, 'on double')]


def test_longer_press_counts_reported_by_the_remote_run_nothing():
    w = setup()
    w.multi_press(ON, 1000, count=3)
    w.run()
    assert w.calls == []


def test_a_fourth_quick_press_counts_as_another_double_press():
    w = setup(on_double_press_exposed=True, helper_double_press_delay=500)
    for at in (1000, 1200, 1400, 1600):
        w.press(ON, at)
    w.run()
    assert w.timeline() == [(1200, 'on double'), (1400, 'on double'), (1600, 'on double')]
