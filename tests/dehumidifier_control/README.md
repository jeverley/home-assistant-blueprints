# Tests for the dehumidifier control blueprint

These run the blueprint's setpoint step in a small simulator, so changes can
be checked before they reach a real dehumidifier. They need Python 3.11 or
later with `jinja2` and `pyyaml`, and nothing from Home Assistant itself.

```
python3 tests/dehumidifier_control/run_tests.py
```

- `-k text` runs only the tests whose name contains the text.
- `-v` shows the traceback of each failure.
- `--blueprint path` runs the tests against another copy of the blueprint, for
  example an older version from git, to check that a test fails without the
  change it covers:

  ```
  git show <commit>:blueprints/automation/dehumidifier_control.yaml > /tmp/old.yaml
  python3 tests/dehumidifier_control/run_tests.py --blueprint /tmp/old.yaml
  ```

A test fails on a failed assertion or on any error, so a broken blueprint or
simulator never passes silently. The runner exits with 1 if any test failed.

## What is here

- `sim.py`: the simulator. It loads the blueprint with a set of inputs (the
  declared defaults plus the test's own), keeps the dehumidifier and the
  humidity sensors as plain states, and runs the blueprint's own **Update
  setpoint** step: its condition template and, when that passes, its
  `humidifier.set_humidity` call, which moves the device's `humidity`
  attribute. Home Assistant's `float` filter, `states`, `state_attr` and
  `is_state`, `now()`, `timedelta` and `states[entity_id]` for a state object
  are modelled, and `trigger.id` comes from the id passed to `run()`. A clock moves with `advance()`, and an entity's `last_changed`
  moves when its state changes, not when only its attributes do. The triggers
  and the on/off and fan control are not run, so a test calls `run()` where a
  trigger would start a run, and `trigger_true()` renders a template
  trigger to check when it would be true. Tests build an automation with `setup()`, change
  states with `set()`, call `run()` and check what it returned or `writes`.
- `test_setpoint.py`: the minimum setpoint change, changes across the
  device's own reading, the dry rule with **Turn off below target**, a current
  humidity sensor, a missing or unavailable target, an oscillating target, and
  the small change settle time (a held change sent once the target settles, a
  target that moves again, attribute-only updates, any run after settling, a
  longer or zero settle time, and the dry rule), and the stale setpoint
  trigger (true while the setpoint is out of date, including while the target
  wobbles, false once it is sent or the target is unavailable, and the dry
  rule).
- `test_structure.py`: every input is declared and used, every input has a
  name, description and default (except the dehumidifier), the setpoint inputs
  are bound and share their section, the target trigger reacts straight away
  while the settle and stale setpoint triggers wait for the settle time, and the `source_url`
  points at this file.

## How the dehumidifier reports and takes its setpoint

- A Pro Breeze 20L on the Tuya cloud integration takes its setpoint in whole
  percent and decides for itself whether to run its compressor, by comparing
  its own reading with the setpoint. That is why a change across the reading
  is always sent.
- The Tuya cloud rejected a setpoint command once (error -9999999) on
  8 December 2026, when the blueprint was sending about 200 setpoint changes a
  day, three quarters of them 2% or less. Replaying that day's targets, a
  minimum change of 2% sends about 129, 3% about 82 and 4% about 41. A
  15 minute settle time adds about 14 a day, and cuts the time the setpoint
  differs from the target by about two thirds.
- The target sensor is a statistics helper with whole-number values that
  wobbles by 1% to 4% every few minutes (222 changes on 8 December 2026). A
  timer on the target's own state rarely reaches 15 minutes, so with a 3%
  minimum the setpoint once stayed out of date for 33 minutes. The
  `setpoint_stale` template trigger times how long the setpoint has differed
  from the target instead, which wobble does not restart. Replaying that day
  with a 3% minimum, it sends 105 changes instead of 92 and caps the lag at
  15 minutes. The target-held check stays as a fallback, since a template
  trigger only fires when it turns true, so it misses a setpoint that was
  already stale at startup or stayed stale after a rejected command.
- The minimum and the settle time are checked in the setpoint step, which
  every run reaches, rather than by delaying the target sensor's trigger,
  since a delay there would leave the other triggers sending every change.

## Writing tests

- Add or update a test for each behaviour change, and run them all before
  committing.
- Work out expected setpoints independently, from the states and the inputs,
  rather than copying them from the simulator's output.
