# Tests for the IKEA RODRET, SOMRIG, TRADFRI and STYRBAR controls blueprint

These run the blueprint in a small simulator, so changes can be checked before
they reach a real remote. They need Python 3.11 or later with `jinja2` and
`pyyaml`, and nothing from Home Assistant itself.

```
python3 tests/ikea_controls/run_tests.py
```

- `-k text` runs only the tests whose name contains the text.
- `-v` shows the traceback of each failure.
- `--blueprint path` runs the tests against another copy of the blueprint, for
  example an older version from git, to check that a test fails without the fix
  it covers:

  ```
  git show <commit>:blueprints/automation/ikea_E1743-E2201-E2213-E2313_control-anything.yaml > /tmp/old.yaml
  python3 tests/ikea_controls/run_tests.py --blueprint /tmp/old.yaml
  ```

A test fails on a failed assertion or on any error, so a broken blueprint or
simulator never passes silently. The runner exits with 1 if any test failed.

## What is here

- `sim.py`: the simulator. It loads the blueprint with a set of inputs and
  models just enough of Home Assistant on a clock that counts milliseconds:
  - Button event entities, whose state is the time of their last event, with
    its `event_type`. Before the first event the state is `unknown`.
  - `button.pressed` fires on `press_end`, or with `press_count` only on a
    `multi_press` event reporting that many presses. Home Assistant fires it
    on `single_press` instead for a remote that has one, such as SOMRIG,
    which the simulator does not model.
  - `button.held` fires on `long_press_start` with `repeat_count` 0, then
    every interval until `long_press_end`, and never 30 seconds or more into
    the hold. A repeat due at the moment of release is not run.
  - `button.hold_ended` fires on `long_press_end`.
  - Remotes going unavailable, which fires no button trigger, renaming a
    button's entity, which changes its attributes but not its state, and
    actions that take a while to finish, such as a call that waits for a
    blind.
  - A run that takes a while to get going after its trigger, as when Home
    Assistant is busy, so the next event can arrive before the run's first
    step.
  - Trigger variables and each trigger's `enabled` template, rendered once
    when the automation is set up. Home Assistant logs an error for an
    enabled trigger with no entities and leaves it out, which the simulator
    keeps in `setup_errors`.
  - Parallel mode, where every trigger starts its own run up to the
    blueprint's `max`, and restart mode, for testing older versions. When a
    run's delay or wait ends on the same millisecond as an event, the run goes
    first, or the event with `setup(wakes_first=False)`, since Home Assistant
    can do either.
  - The `choose`, `if`, `sequence`, `delay`, `wait_for_trigger` (with a
    `state_changed` event trigger, the only kind Home Assistant lets a wait
    aim at a templated entity), `repeat`, `variables`, `stop` and
    `condition` steps, and the `as_datetime`, `device_id`, `area_id`,
    `states` and `state_attr` template functions.

  Tests build an automation with `setup()`, where every action input records
  `"<button> <gesture>"` (for example `on double`) with the button entity,
  `remote_device`, `remote_area` and, for holds, the repeat count. They then
  queue gestures with `press()`, `multi_press()`, `hold()`,
  `unavailable()` and `rename()`, call `run()`, and check `timeline()` or
  `calls`. `setup(slow={'on double': 1350})` makes that action take 1350 ms,
  and `setup(start_lag=50)` makes every run start 50 ms after its trigger.
- `test_press.py`: single presses, virtual double presses and their delays,
  bursts of three to six presses with quick and slow actions, where a burst
  ends, a press exactly on the delay in either order, a second press that
  arrives before the first press starts waiting, presses after a hold, with
  the remote unavailable or with the entity renamed, and double presses
  reported by the remote.
- `test_hold.py`: hold repeats, the max number of loops, release, the
  30 second limit, presses on other buttons during a hold, slow hold actions
  piling up runs, and a hold straight after a press or partway through a
  burst.
- `test_remotes.py`: several remotes in one automation, presses on
  different buttons while a single press waits out its double press delay,
  and buttons left empty, which must set up without errors.
- `test_structure.py`: every button and gesture has one trigger and one action
  option, every trigger is switched off by its own button's list, every input
  is declared and used, and every input has a name, description and default.

## How the remotes report presses

- RODRET, TRADFRI and STYRBAR send `press_end` for every press, so the
  blueprint counts double presses itself. On a STYRBAR on the office switch
  on 6 December 2026, on and off presses about 0.29 s apart came through,
  and faster ones arrived as one press, while left and right reported
  presses 0.18 s apart.
- SOMRIG counts presses itself. Its ZHA quirk (`somrigsmartbtn.py` in
  zha-device-handlers, with event entities from November 2026) sends
  `single_press` once no second press follows and `multi_press` with a press
  count of 2 for a double press, and no `press_end`. So `button.pressed`
  fires on `single_press` alone, a double press never also runs the press
  action, and the virtual double press stays off. This comes from the quirk
  source and has not been checked on a real SOMRIG.

## Differences from the old ZHA/Z2M version

The blueprint replaced one built on ZHA events and Zigbee2MQTT topics, in
single mode. Side by side in a simulator on 6 December 2026, it behaves the
same for single presses, double presses and hold repeats, and differs on
purpose in these ways:

- Three or more quick presses run the double press once and leave the rest
  unhandled. The old version ran the double press for the second press, then
  started counting again, so three ran a double then a single press and four
  ran two doubles.
- A press on another button or remote while a single press waits, or during
  a hold, now runs as well, where the old version dropped it.
- Left then right in quick succession on a STYRBAR are two presses, where the
  old version took them as a double press of the first.
- Holding left or right on a STYRBAR no longer also runs the on press action,
  so the old **Decouple left/right hold** option is gone.
- Holds stop repeating after 30 seconds, and there is a release action.
- Holding a button straight after pressing it runs the hold, where the old
  version ran the press and dropped the hold.

## Writing tests

- Add or update a test for each behaviour change, and run them all before
  committing.
- Work out expected times independently, from the gestures and the inputs,
  rather than copying them from the simulator's output.
- What the simulator assumes about the button triggers comes from Home
  Assistant 2026.12 and traces on real RODRET and STYRBAR remotes. If Home
  Assistant changes how they behave, change `sim.py` to match and say why.
