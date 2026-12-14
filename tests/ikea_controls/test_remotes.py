"""Several remotes in one automation, and presses on different buttons."""
from sim import button, setup


def test_actions_know_which_remote_was_used():
    w = setup(remotes=('office', 'bedroom'))
    w.press(button('bedroom', 'off'), 1000)
    w.press(button('office', 'on'), 2000)
    w.run()
    assert [(c.name, c.data) for c in w.calls] == [
        ('off press', {'entity': 'event.bedroom_remote_off_button',
                       'device': 'device_bedroom', 'area': 'bedroom'}),
        ('on press', {'entity': 'event.office_remote_on_button',
                      'device': 'device_office', 'area': 'office'}),
    ]


def test_presses_on_two_remotes_are_not_a_double_press():
    w = setup(remotes=('office', 'bedroom'), on_double_press_exposed=True,
              helper_double_press_delay=500)
    w.press(button('office', 'on'), 1000)
    w.press(button('bedroom', 'on'), 1200)
    w.run()
    assert 'on double' not in w.names()


def test_presses_on_two_buttons_are_not_a_double_press():
    w = setup(on_double_press_exposed=True, off_double_press_exposed=True,
              helper_double_press_delay=500)
    w.press(button('office', 'on'), 1000)
    w.press(button('office', 'off'), 1200)
    w.run()
    assert 'on double' not in w.names() and 'off double' not in w.names()


# Each press has its own run, so a single press waiting out its double press
# delay still runs when another button or remote is used in that time.

def test_another_button_during_the_delay_leaves_the_waiting_press_to_run():
    w = setup(on_double_press_exposed=True, helper_double_press_delay=500)
    w.press(button('office', 'on'), 1000)
    w.press(button('office', 'left'), 1200)
    w.run()
    assert w.timeline() == [(1200, 'left press'), (1500, 'on press')]


def test_another_remote_during_the_delay_leaves_the_waiting_press_to_run():
    w = setup(remotes=('office', 'bedroom'), on_double_press_exposed=True,
              helper_double_press_delay=500)
    w.press(button('office', 'on'), 1000)
    w.press(button('bedroom', 'on'), 1200)
    w.run()
    assert [(c.at, c.name, c.data['area']) for c in w.calls] == [
        (1500, 'on press', 'office'), (1700, 'on press', 'bedroom')]


def test_two_buttons_each_waiting_both_run():
    w = setup(on_double_press_exposed=True, off_double_press_exposed=True,
              helper_double_press_delay=500)
    w.press(button('office', 'on'), 1000)
    w.press(button('office', 'off'), 1200)
    w.run()
    assert w.timeline() == [(1500, 'on press'), (1700, 'off press')]


def test_a_press_after_the_delay_leaves_the_earlier_press_alone():
    w = setup(on_double_press_exposed=True, helper_double_press_delay=500)
    w.press(button('office', 'on'), 1000)
    w.press(button('office', 'left'), 1600)
    w.run()
    assert w.timeline() == [(1500, 'on press'), (1600, 'left press')]


# Home Assistant logs an error for each trigger with no entities, so the
# triggers of a button with none picked must be switched off.

def test_buttons_left_empty_set_up_without_errors():
    w = setup(left_buttons=[], right_buttons=[])
    assert w.setup_errors == []
    assert not any(t['id'].startswith(('left_', 'right_')) for t in w.triggers)


def test_buttons_still_work_when_others_are_left_empty():
    w = setup(left_buttons=[], right_buttons=[], on_double_press_exposed=True,
              helper_double_press_delay=500)
    w.press(button('office', 'on'), 1000)
    w.press(button('office', 'on'), 1200)
    w.press(button('office', 'off'), 3000)
    w.hold(button('office', 'off'), 5000, 200)
    w.press(button('office', 'left'), 7000)
    w.run()
    assert w.names() == ['on double', 'off press', 'off hold', 'off release']
    assert len(w.triggers) == 8
