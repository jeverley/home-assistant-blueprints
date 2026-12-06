"""Holds and releases."""
from sim import button, setup

ON = button('office', 'on')
OFF = button('office', 'off')
LEFT = button('office', 'left')


def test_hold_repeats_every_interval_up_to_the_max_loops():
    w = setup(helper_hold_delay=500, helper_max_loops=3)
    w.hold(ON, 1000, 5000)
    w.run()
    assert w.timeline() == [(1000, 'on hold'), (1500, 'on hold'), (2000, 'on hold'),
                            (6000, 'on release')]
    assert [c.data['repeat'] for c in w.calls if c.name == 'on hold'] == [0, 1, 2]


def test_release_stops_the_repeats():
    w = setup(helper_hold_delay=500, helper_max_loops=20)
    w.hold(OFF, 1000, 1200)
    w.run()
    assert w.timeline() == [(1000, 'off hold'), (1500, 'off hold'), (2000, 'off hold'),
                            (2200, 'off release')]


def test_short_hold_runs_the_hold_action_once_then_the_release():
    # A 92 ms hold, as on the office switch's right button at 12:14:58.
    w = setup()
    w.hold(ON, 1000, 92)
    w.run()
    assert w.timeline() == [(1000, 'on hold'), (1092, 'on release')]


def test_hold_stops_repeating_after_30_seconds():
    w = setup(helper_hold_delay=1000, helper_max_loops=300)
    w.hold(ON, 0, 40_000)
    w.run()
    holds = [c.at for c in w.calls if c.name == 'on hold']
    assert holds == list(range(0, 30_000, 1000)), holds
    assert w.calls[-1].name == 'on release' and w.calls[-1].at == 40_000


def test_left_and_right_use_their_own_hold_interval_and_max_loops():
    w = setup(helper_hold_delay=500, helper_max_loops=20,
              helper_hold_left_right_delay=250, helper_max_left_right_loops=2)
    w.hold(LEFT, 1000, 2000)
    w.run()
    w.hold(ON, 5000, 1100)
    w.run()
    assert w.timeline() == [(1000, 'left hold'), (1250, 'left hold'), (3000, 'left release'),
                            (5000, 'on hold'), (5500, 'on hold'), (6000, 'on hold'),
                            (6100, 'on release')]


def test_hold_ending_on_a_repeat_runs_the_release_without_that_repeat():
    # The repeat due at the moment the button is let go is not run.
    w = setup(helper_hold_delay=500)
    w.hold(ON, 1000, 1000)
    w.run()
    assert w.timeline() == [(1000, 'on hold'), (1500, 'on hold'), (2000, 'on release')]


def test_holding_one_remote_does_not_repeat_on_the_other():
    w = setup(remotes=('office', 'bedroom'), helper_hold_delay=500)
    w.hold(button('bedroom', 'on'), 1000, 1200)
    w.run()
    assert {c.data['area'] for c in w.calls} == {'bedroom'}
    assert w.timeline() == [(1000, 'on hold'), (1500, 'on hold'), (2000, 'on hold'),
                            (2200, 'on release')]


def test_press_on_another_button_during_a_hold_runs():
    w = setup(off_double_press_exposed=True, helper_double_press_delay=500,
              helper_hold_delay=500)
    w.hold(ON, 1000, 3000)
    w.press(OFF, 2200)
    w.run()
    assert (2700, 'off press') in w.timeline()
    assert [t for t, n in w.timeline() if n == 'on hold'] == [1000, 1500, 2000, 2500, 3000, 3500]


def test_press_on_another_remote_during_a_hold_runs():
    w = setup(remotes=('office', 'bedroom'), helper_hold_delay=500)
    w.hold(ON, 1000, 3000)
    w.press(button('bedroom', 'off'), 2200)
    w.run()
    assert (2200, 'off press') in w.timeline()


def test_slow_hold_repeats_leave_room_for_other_buttons():
    # Every repeat is its own run, so a hold action slower than the interval
    # piles up runs. A 3 s action every 100 ms keeps 25 running here, and the
    # automation's limit must still leave room for a press on another button.
    w = setup(helper_hold_delay=100, helper_max_loops=300, slow={'on hold': 3000})
    w.hold(ON, 1000, 3000)
    w.press(OFF, 3500)
    w.run()
    assert (3500, 'off press') in w.timeline()
    assert w.dropped == 0


def test_hold_starting_during_the_delay_drops_the_waiting_press():
    # Holding the same button straight after a press is a new gesture, so the
    # earlier press does not run once its delay is up.
    w = setup(on_double_press_exposed=True, helper_double_press_delay=500,
              helper_hold_delay=1000)
    w.press(ON, 1000)
    w.hold(ON, 1200, 600)
    w.run()
    assert w.timeline() == [(1200, 'on hold'), (1800, 'on release')]


def test_hold_after_a_double_press_ends_the_burst():
    w = setup(on_double_press_exposed=True, helper_double_press_delay=500,
              helper_hold_delay=1000)
    w.press(ON, 1000)
    w.press(ON, 1200)
    w.hold(ON, 1400, 500)
    w.press(ON, 2100)
    w.run()
    assert w.timeline() == [(1200, 'on double'), (1400, 'on hold'), (1900, 'on release'),
                            (2600, 'on press')]


def test_hold_after_three_quick_presses_runs_only_the_double_press_and_hold():
    w = setup(on_double_press_exposed=True, helper_double_press_delay=500,
              helper_hold_delay=1000)
    for at in (1000, 1200, 1400):
        w.press(ON, at)
    w.hold(ON, 1600, 500)
    w.run()
    assert w.timeline() == [(1200, 'on double'), (1600, 'on hold'), (2100, 'on release')]
