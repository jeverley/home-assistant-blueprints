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


# Known limitation: in restart mode any trigger cancels the run in progress,
# so a single press still waiting out its double press delay is dropped when
# another button is used in that time. These tests pin the current behaviour
# down so a fix shows up as a deliberate change.

def test_known_limitation_another_button_during_the_delay_drops_the_waiting_press():
    w = setup(on_double_press_exposed=True, helper_double_press_delay=500)
    w.press(button('office', 'on'), 1000)
    w.press(button('office', 'left'), 1200)
    w.run()
    assert w.timeline() == [(1200, 'left press')]


def test_known_limitation_another_remote_during_the_delay_drops_the_waiting_press():
    w = setup(remotes=('office', 'bedroom'), on_double_press_exposed=True,
              helper_double_press_delay=500)
    w.press(button('office', 'on'), 1000)
    w.press(button('bedroom', 'on'), 1200)
    w.run()
    assert w.timeline() == [(1700, 'on press')]
    assert w.calls[0].data['area'] == 'bedroom'


def test_a_press_after_the_delay_leaves_the_earlier_press_alone():
    w = setup(on_double_press_exposed=True, helper_double_press_delay=500)
    w.press(button('office', 'on'), 1000)
    w.press(button('office', 'left'), 1600)
    w.run()
    assert w.timeline() == [(1500, 'on press'), (1600, 'left press')]
