# Home Assistant blueprints

## Writing style
- Never use an em dash, or `--` in its place. Avoid colon reveals ("The fix: ...").
- Follow Home Assistant style: sentence case for names and headings, and
  input descriptions that lead with what the input does.
- Comments explain why, in plain sentences. Keep the README in step with the
  blueprints.

## Process
- When asked a question, discuss and recommend first. Wait for approval
  before changing code.
- Develop on the session branch. Once approved, squash onto main and merge
  main back into the branch.
- Add or update a test for each behaviour change where a blueprint has tests,
  and run them before every commit.
- Ask before making a breaking change (to inputs, stored state or behaviour
  users rely on), and say what the user must do after re-importing.
- Show any data taken from uploads or the user's Home Assistant before
  committing it.
- Ask before re-importing a blueprint or writing to the user's Home
  Assistant (entities, settings, helpers). Reading is fine. An approval
  covers the task it was given for, not later ones.
- Never include model identifiers in commits or files.

## Blueprint notes
Read a blueprint's notes before changing it:
- Sonoff TP-WGZBA smart schedule: `tests/sonoff_tp_wgzba_smart_schedule/README.md`
