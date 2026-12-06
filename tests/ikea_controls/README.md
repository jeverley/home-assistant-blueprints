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
    `multi_press` event reporting that many presses.
  - `button.held` fires on `long_press_start` with `repeat_count` 0, then
    every interval until `long_press_end`, and never 30 seconds or more into
    the hold. A repeat due at the moment of release is not run.
  - `button.hold_ended` fires on `long_press_end`.
  - Restart mode: every trigger cancels the run in progress. At the same
    millisecond, a run waking from a delay goes before a new event.
  - The `choose`, `if`, `sequence`, `delay` and `condition` steps, and the
    `as_datetime`, `device_id` and `area_id` template functions.

  Tests build an automation with `setup()`, where every action input records
  `"<button> <gesture>"` (for example `on double`) with the button entity,
  `remote_device`, `remote_area` and, for holds, the repeat count. They then
  queue gestures with `press()`, `multi_press()` and `hold()`, call `run()`,
  and check `timeline()` or `calls`.
- `test_press.py`: single presses, virtual double presses and their delays,
  presses after a hold, and double presses reported by the remote.
- `test_hold.py`: hold repeats, the max number of loops, release, and the
  30 second limit.
- `test_remotes.py`: several remotes in one automation, and presses on
  different buttons. Two `known_limitation` tests pin down that a single press
  still waiting out its double press delay is dropped when another button or
  remote is used in that time.
- `test_structure.py`: every button and gesture has one trigger and one action
  option, every input is declared and used, and every input has a name,
  description and default.

## Writing tests

- Add or update a test for each behaviour change, and run them all before
  committing.
- Work out expected times independently, from the gestures and the inputs,
  rather than copying them from the simulator's output.
- What the simulator assumes about the button triggers comes from Home
  Assistant 2026.12 and traces on real RODRET and STYRBAR remotes. If Home
  Assistant changes how they behave, change `sim.py` to match and say why.
