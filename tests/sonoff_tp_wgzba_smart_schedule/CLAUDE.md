# Sonoff TP-WGZBA smart schedule

- Blueprint: `blueprints/automation/sonoff_tp_wgzba_smart_schedule.yaml`.
- Run the simulator tests: `python3 tests/sonoff_tp_wgzba_smart_schedule/run_tests.py`
- Real mornings for replay tests live in `data/`. Check expected figures with
  independent code rather than copying them from the blueprint's own output.
- The State helper is limited to 255 characters. Keep stored keys short, and
  check new state against the length test.
- Don't suggest changing the boiler or radiator settings.
