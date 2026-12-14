# Home Assistant Blueprints

Blueprints I've created for my own personal use, support is not guaranteed.

## Sonoff TP-WGZBA smart schedule

[![Open your Home Assistant instance and show the blueprint import dialog with a specific blueprint pre-filled.](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fjeverley%2Fhome-assistant-blueprints%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fsonoff_tp_wgzba_smart_schedule.yaml)

File: [`blueprints/automation/sonoff_tp_wgzba_smart_schedule.yaml`](blueprints/automation/sonoff_tp_wgzba_smart_schedule.yaml). Requires Home Assistant 2026.11.0 or later.

Built for Sonoff TP-WGZBA Zigbee thermostats on ZHA. Create one automation per thermostat (zone) and pick the thermostat device. The blueprint finds the device's schedule and override entities itself. Each automation also needs its own **Text helper** for its working state: create one under **Settings** > **Devices & services** > **Helpers** > **Create helper** > **Text**, set its **Maximum length** to 255, and pick it as the **State helper**.

### What it does

- **Geofencing:**
  - **Away schedule:** Schedule 3 when nobody is home (the home zone is empty and no area is occupied). Any running override is ended as it switches, and one started while away (a Boost on the way home) is left alone. When off, the group follows Occupancy while nobody is home, and only the routine's own Timer is ended.
  - **Pre-heat**, part of the away schedule: while nobody is home, once someone heading home is within the geofencing distance and has made real progress towards home, it switches to the pre-heat group (Schedule 2 by default) so the house warms before they arrive. See [Geofencing](#geofencing) below.
- **Occupancy:** switches the thermostat's active schedule group using the native occupancy and zone triggers and conditions.
  - Schedule 1 when the heated areas are occupied.
  - Schedule 2 when the heated areas are empty.
  - Schedules 1 and 2 leave your own Boost or Timer override alone, and switch once it ends. The routine's own Timers (the routine pressed Apply last) don't hold up a switch. Their stage is worked out again from the new group's schedule and the Timer replaced.
  - With **Follow occupancy** turned off, or no heated areas set, Schedule 1 is used whenever someone is home, for areas you want on their occupied schedule all day.
- **Windows** (on by default, with **Window control**): once a window in the heated areas has been open for the **Window delay** (2 minutes by default), the thermostat's **External contact sensor** is turned on, so the thermostat suspends its heating, and a warm-up being measured is dropped. Nothing else is written to the thermostat while it is on. Once every window has closed, it is turned off, the heating resumes and the routine picks up where it left off. It works in any mode and leaves your Boost, Timer or hand adjustment as it is. It only turns off a contact sensor it turned on itself, and if you turn it off while a window is still open, it stays off until the windows have closed. It uses the native window triggers and conditions, which find binary sensors with the window device class in the heated areas. The **External contact sensor** switch needs a version of the quirk that has it (added to PR #5201 in November 2026).
- **Routine:** moves the start of the morning heating to match the next waking alarm. The wake-up start is the alarm minus the lead. With **Warm on time** on, that is the warm-up time, learned once a morning has been measured (see [Warm on time](#warm-on-time) below). Otherwise the morning starts at the alarm. Period 2's usual length counts from the alarm, so the room is warm when you get up and stays warm as long as usual. Early, late, wake and catch-up runs read today's schedule for the active group from the thermostat's schedule entities and count the configured periods (period 1 is fixed at 00:00, and counting stops at the first unset period). They only fetch it from the thermostat when those entities may be out of date: just after midnight, after a schedule group change, after a schedule entity changed (an edit, a restart or the thermostat rejoining), or when one cannot be read. Otherwise they use what is already shown, which saves Zigbee traffic on reloads. The schedule group is likewise only written when it changes.
  - **Early alarm** (wake-up start at or before period 2): today's morning starts early, at the schedule's own temperatures.

    | Configured periods | Typical schedule | What happens |
    | --- | --- | --- |
    | 1 | Period 1 all day | Nothing to start early, so nothing happens |
    | 2 or 3, or a period 2 over 3 hours | Night, day (and evening setback), or night, day, evening, night | Period 2 starts early and runs until its usual start, so period 3 is never pulled into the morning |
    | 4 or more, with a period 2 of up to 3 hours | Night, morning, daytime, ... | The morning shifts earlier. Period 2 runs from the early start until its usual length after the alarm (never past period 4), then period 3 runs until its usual start, when the device schedule carries on |

  - **Late alarm** (wake-up start after period 2): just before period 2's usual start, period 1's temperature is held until the wake-up start. With 2 or 3 periods, or a period 2 over 3 hours, the device schedule then carries on with period 2 at its usual times. With 4 or more and a period 2 of up to 3 hours, period 2 then runs until its usual length after the alarm (never past period 4), so period 3 starts later and later periods keep their usual times.

  - **Someone up early:** when the awake sensor turns on (and stays on for the **Getting up delay**, if set), the wake-up starts now, as if the alarm were early. With no alarm set, this still starts the morning early. During a late hold, it ends the hold and, with 4 or more periods and a period 2 of up to 3 hours, runs period 2 for its usual length from now. Leave the awake sensors empty to only follow the alarm.
  - **Bedtime:** when the awake sensor has been off for the **Bedtime delay** during the period just before the evening setback (the last period with 3 or more periods, or period 1 again at midnight with 2), the setback starts early as a Timer at its temperature until its usual start. If someone gets up again before then, the Timer ends. Like the morning, bedtime needs someone home (the home zone or any area) rather than someone in an area, since people asleep may not show on occupancy sensors.
  - Each of these (early alarm, late alarm, wake-up and bedtime) has its own toggle. Getting up and bedtime are off by default, as they need awake sensors: turn them on once you add some.

  Each stage is a Timer override on the thermostat, so it keeps running if Home Assistant restarts.
- **Warm on time** (on by default): each period warmer than the one before, and the alarm morning, starts early by the warm-up time, so the room is warm when it begins. See [Warm on time](#warm-on-time) below.
- **Skips:** alarm-based changes only happen when the alarm is today; a wake-up works with no alarm or a later one. The wake-up is skipped when period 2 is not warmer than period 1, when a schedule temperature cannot be read, when an override is already running, or when nobody is home.
- **Catch up:** a catch-up run re-checks everything (schedule group, then the routine) when Home Assistant starts, when automations reload, 5 minutes after the schedule was last edited, or when you press **Run actions**. When the blueprint changes the schedule group, it plans the routine again for the new group's periods if a routine is running, today's alarm is still ahead or someone is up. A change made by hand is picked up by the next run that plans the routine, which fetches the new group's schedule. Anything deferred or missed is applied then.
- **Resilience:** runs in queued mode (max 25, silent) and never waits on people, so runs finish in seconds. It saves its state to the State helper before any thermostat call that depends on it, so if the thermostat is not answering, the run stops with the error in its trace instead of acting on a schedule it could not read or a half-applied Timer, and the next run picks up from the saved plan. While the thermostat is not ready (its schedule group reads `unavailable` or `unknown`, as at startup, or any entity the blueprint writes to or presses is `unavailable`, as while ZHA reloads), each run stops at its start without touching it, including queued runs and **Run actions**. This matters because a ZHA call to an unavailable entity can wait forever for a reply, which would hold up every queued run behind it. What those runs would have done is not kept: a catch-up runs once all those entities are back and works everything out afresh, and the stopped run's trace lists the unavailable entities under `unavailable_entities`. Home Assistant has no timeout for an action call, so a call already under way when ZHA reloads can still hang: if a run is stuck on a thermostat call, turn the automation off and on again to clear it. It stops with an error in the trace if the device is missing an expected entity or one is disabled. A 30 second wait after ending or applying an override lets the thermostat report its new state, and a Timer is only replaced once ours has ended.

#### Example (4 periods)

Schedule 00:00 16 °C, 06:30 21 °C, 08:00 18 °C, 22:00 16 °C, with a learned lead of 30 minutes.

| Time | Usual schedule | Alarm 05:30 (early) | Alarm 09:00 (late) |
| --- | --- | --- | --- |
| 05:00 to 06:30 | 16 °C | 21 °C | 16 °C |
| 06:30 to 07:00 | 21 °C | 21 °C (until 90 minutes after the alarm) | 16 °C (held) |
| 07:00 to 08:00 | 21 °C | 18 °C | 16 °C (held) |
| 08:00 to 08:30 | 18 °C | 18 °C | 16 °C (held) |
| 08:30 to 10:30 | 18 °C | 18 °C | 21 °C (until 90 minutes after the alarm) |
| From 10:30 | 18 °C | 18 °C | 18 °C |

#### Warm on time

**Warm on time** starts the heating early by the warm-up time (see [Learning the warm-up time](#learning-the-warm-up-time) below), so the room is warm when it is wanted rather than warming from then. With it off, alarm mornings start at the alarm and every period at its usual time. With it on, an alarm morning or late hold starts that long before the alarm, and each period warmer than the one before starts that long before its usual time, when there is no alarm involved.

A period's early start is a Timer at that period's temperature until its usual start, then the thermostat's schedule carries on. It only starts when:

- the room is cool enough for the thermostat to heat for the period (at or below its temperature plus the **Heating low threshold**), so a room that is already warm is left alone;
- no other routine plan is running, no override is running, and someone is home;
- for period 2, no alarm still ahead today will move the morning (its **Early alarm** or **Late alarm** toggle is on) and there is no morning plan today, so alarm mornings and late holds are unchanged. If someone gets up during it, it becomes a getting-up morning, so period 2 counts its usual length from then.

If the schedule group changes and the new group has no warmer period starting then, the early start ends. Pressing Exit cancels it for that period. If your own override is running when the window opens, the early start begins once it ends, if there is still time.

| Example (downstairs, learned 7 minutes of dead time, a 64 minute response and a 5.3 °C headroom) | Warm on time off | Warm on time on |
| --- | --- | --- |
| Weekend, no alarm, room 19.0 °C, period 2 at 07:00 (21 °C) | 21 °C from 07:00 | 21 °C from 06:23 |
| Evening period at 17:00 (20 °C after 19 °C), room 19.2 °C | 20 °C from 17:00 | 20 °C from 16:43 |
| Evening, room already 19.5 °C | Heats from 17:00 as usual | The same, as no early start is needed |

#### Learning the warm-up time

The routine always learns the warm-up time. It measures each morning it starts (including an early start for period 2), and each morning the thermostat's own schedule starts period 2 with someone home and no routine morning that day (for example with no alarm set, but not after a routine morning you cancelled, which has already warmed the room), since both warm up from the same overnight cool-down. Other times of day are not measured, because the house warms differently once it is already partly warm.

A warm-up takes a fixed **dead time** before the room starts to warm (the boiler starting, the radiators heating up and the heat reaching the thermostat). Then the room warms quickly at first and more slowly as it nears the most the heating can raise it, its **headroom** above where it started; the **response** in minutes sets how quickly. The thermostat reports its temperature when it has moved 0.1 °C since its last report, and every 15 minutes, and each report is the reading at the moment it was sent. So each measurement notes the start (the time and room temperature when period 2's temperature is applied), the first report at least 0.2 °C above that (the reading wobbles by 0.1 °C even at rest, so a report just above the start can come before the room warms), a middle report (the first report after that one at or past 70% of the way to the target, where the room is slowing, so it shows how the room levels off), and the highest report while heating (a reading that falls back is left out). It ends at the first report at or above the target, as the aim is the scheduled temperature at the scheduled time; what the thermostat does about its own stop point after that (its target plus its **Heating high threshold**) does not count. If the target drops first (the routine's Timer ends or a cooler period starts) or is raised (a later period's early start), it ends at the highest report. If the thermostat goes idle before reporting the target, it ends at its stop point, exactly when it went idle, when the highest report was within 0.15 °C of it (a 0.1 °C reporting step and rounding) or a report at or above the target came with the idle (as with a high threshold of 0), or at the highest report if the idle came as the routine's Timer ended or a period started; otherwise, as when an open window stops the heating, it is not counted. The first report, the middle report and the end are fitted to the warm-up curve, choosing the headroom that fits them best and solving the dead time and response. With no report between the first and the end, two points cannot show how the room levels off, so the learned headroom is kept (but at least 0.5 °C above the end's rise) and the other two are solved from those two. Each morning measures all three, and its curve is averaged with the one learned so far, with each new morning counting fully and earlier ones a little less (80% as much each morning), so about the last five mornings matter most and it follows the seasons. A morning that rises less than 1 °C shows less of the curve, so it counts in proportion (a 0.5 °C rise counts half). The curves are averaged as warm-ups, not value by value: how far each has risen is averaged at three times (about 18%, 55% and 86% of the way up), and the curve through those averages is learned. A large headroom with a slow response and a small headroom with a fast one can describe nearly the same warm-up, so averaging the values apart would give a curve neither morning showed.

Warm-ups of less than 0.4 °C (or less than 0.2 °C between the first report and the end, as when only one report came), ones interrupted by a group change, your own override, a cancelled routine or a target you change by hand, ones the thermostat does not heat for, or only starts heating more than 2 minutes in (read from its **HVAC action**), and ones over 4 hours are not counted. The **HVAC action** sensor shows whether the thermostat heats and when it goes idle, so it must be enabled. The reports are read from the thermostat's climate entity.

The lead is the dead time plus the response times ln(headroom / (headroom − rise)), for the rise from the room temperature now to the target, kept between 10 and 180 minutes. So a colder room starts earlier, and each extra degree takes longer than the last; a rise at or beyond the headroom gets the full 180 minutes. Until a morning has been measured, it uses a typical radiator system's 10 minutes of dead time, a 35 minute response and a 3 °C headroom, so a 1 °C rise starts about 24 minutes early. The first morning that rises 1 °C or more replaces these completely; smaller rises count in proportion, so it takes three 0.5 °C mornings. This is only used with **Warm on time** on. With it off, an alarm morning starts at the alarm (5 minutes before it, while the alarm sensor still shows it) and nothing else starts early. What has been learned is kept in the State helper (`l.v`: the mornings' weight, dead time, response and headroom, used once the weight reaches 1; `l.m`: a measurement in progress, as its start time, room temperature and target, then the first, highest and middle reports as seconds after the start and value).

### Inputs

| Section | Inputs |
| --- | --- |
| Thermostat | the TP-WGZBA device, state helper (required), heated areas (none, used by occupancy and windows), Warm on time (on) |
| Geofencing | away schedule (on), home zone (default `zone.home`), geofencing distance (10 km, 0 to turn pre-heating off), progress distance (500 m), pre-heat schedule group (Schedule 2), geofencing timeout (45 min), Proximity devices (found from the home zone) |
| Occupancy | follow occupancy (on), occupied delay (1 min), empty delay (5 min, also used by the away schedule; 5 min with follow occupancy off) |
| Windows | window control (on), window delay (2 min) |
| Routine | next waking alarm sensor (optional, none), early alarm (on), late alarm (on), awake sensors (none), getting up (off), getting up delay (0), bedtime (off), bedtime delay (15 min) |

### Example configurations

| Setting | Bedroom | Living room |
| --- | --- | --- |
| Heated areas | Bedroom | Living room |
| Awake sensors | Someone up helper | Someone up helper |
| Getting up | On | On |
| Bedtime | Off | On |
| Pre-heat schedule group | Schedule 2 | Schedule 1 |

Temperatures come from each thermostat's own schedule, so set the morning periods on the device.

### Awake sensors

Any binary sensor or input boolean that is **on while anyone is up**, **off once everyone is asleep**, and **unknown** (or unavailable) when it can't tell. Only an explicit `on` or `off` counts, so unknown never starts the morning or bedtime. It drives both ends of the day:
- Turning on (held for the **Getting up delay**, if set) means someone is up, when **Getting up** is on.
- Turning off (held for the **Bedtime delay**, 15 minutes by default) is bedtime, when **Bedtime** is on. If it turns on again before the usual setback time, the early setback ends.

Each automation uses it only for its own thermostat, so you can turn getting up or bedtime off for a bedroom and keep them for a living room.

The sensor has to tell real getting up from a trip to the bathroom, and real bedtime from a quiet afternoon, by itself. The blueprint has no time window of its own. Motion sensors alone are a poor signal, so build a helper that smooths them out. Both of these can be set up in the UI under **Settings** > **Devices & services** > **Helpers**:

- **Time active in a window (most robust):**
  1. A **Group** (binary sensor) of your home's motion sensors.
  2. A **History stats** sensor on the group: type **time**, state `on`, start `{{ now() - timedelta(minutes=15) }}`, end `{{ now() }}`.
  3. A **Threshold** sensor on the history stats: upper limit 0.08 hours (5 minutes), with a small hysteresis.

  This turns on after about 5 minutes of motion within 15 minutes, wherever it happens, and off about 15 minutes after the house goes quiet. Pauses and moving between rooms only lower the total, and a short bathroom trip stays under the limit. Use it with a **Getting up delay** of zero.
- **Motion held through short pauses (simpler):** a **Template** binary sensor that is on while any motion sensor in the group is on, with **Delay off** set to about 2 minutes. Use it with a **Getting up delay** of around 10 minutes and a longer **Bedtime delay**.

A quiet evening on the sofa can look like everyone asleep to motion sensors. Keep the sensor on while there are other signs of people up, for example by grouping the motion helper with the TV or the living room lights (a **Group** with **All entities** off, so it is on when any member is on), or use a **Bayesian** sensor that combines motion with signals such as phones charging or bedroom lights.

To limit it to the hours when getting up or going to bed is plausible, wrap it in a **Template** binary sensor that is unknown at other times, by returning `none`. For example, to ignore the middle of the night and the daytime:

```jinja
{% set h = now().hour %}
{% if 5 <= h < 11 or h >= 19 or h < 1 %}
  {{ is_state('binary_sensor.someone_moving', 'on') }}
{% else %}
  {{ none }}
{% endif %}
```

A 03:00 trip to the bathroom then does not start the morning, and a quiet afternoon does not start bedtime. When it becomes known again, an `off` still has to last the **Bedtime delay**.

### Geofencing

Geofencing uses the built-in **Proximity** integration. Add it under **Settings** > **Devices & services** > **Add integration** > **Proximity**: track the home zone, add the household's people (they need a location from GPS, such as the companion app), ignore zones like Work if you want, and set the **tolerance** to 100 m, its maximum. Proximity compares each location update with the previous one, so a small tolerance turns GPS wobble while someone stays put (often 10 to 40 m) into a stream of `towards` readings, and each one starts pre-heating. A drive home moves hundreds of metres between updates, so it is still picked up straight away. Walking may read as `stationary` if the phone reports location very often.

The blueprint finds that Proximity entry by its name, which defaults to the home zone's name, and reads each person's distance and direction of travel sensors. Someone counts as heading home when they are within the geofencing distance, moving `towards` home, and at least the **Progress distance** (500 m by default) closer than the furthest they have been since leaving. That last condition stops pre-heating while someone is somewhere nearby and their readings wobble towards home. In testing on a day out, it removed every false pre-heat (people at a shop 5.8 km away, and out for the evening 3.7 km away) and still pre-heated both journeys home, 10 and 6.5 minutes before arriving. The furthest points are kept in the State helper (`g`, one per person in the order of their distance sensors' entity ids, in hundreds of metres, reset once they are within 100 m of home), and a short run records each time someone heading away passes theirs by a quarter of the progress distance. These runs don't need the thermostat, so they still record while it is unavailable. Set the progress distance to 0 to pre-heat as soon as someone heads home. If the entry has been renamed, or the zone has, pick it under **Proximity devices**. Distances are converted from Proximity's unit (metres, kilometres or miles).

While nobody is home, someone heading home switches the thermostat to the pre-heat group and records the time in the State helper. Pre-heating carries on until someone gets home, even if they stop on the way, or until the geofencing timeout passes, when it goes back to Schedule 3. If someone is still shown heading home then, it pre-heats again only once they stop and set off again, so a stuck reading cannot keep the house warm. To stop pre-heating but keep the away schedule, set **Geofencing distance** to 0.

### Requirements and caveats

- The thermostat's **Device work mode** must be **Schedule** for the schedule groups and the routine to have any effect. Setting it to **Manual** or **Off** pauses the routine until it is set back to Schedule. Choosing the **Heat** HVAC mode on the climate entity (in the climate card or an automation) also sets it to Manual, while changing the target temperature only holds until the next period.
- Needs ZHA support for the TP-WGZBA schedule and override entities, added in [zigpy/zha-device-handlers PR #5201](https://github.com/zigpy/zha-device-handlers/pull/5201). Entities are matched by their default entity ID endings (for example `select.*_schedule_group`, `sensor.*_override_mode`, `sensor.*_device_work_mode_state`, `select.*_schedule_period_2_time`, `switch.*_external_contact_sensor`), so keep those. Renaming the device part is fine.
- Needs thermostat firmware 0x00001008 or later, which reports the temperature every 0.1 °C. Learning the warm-up time relies on those reports, and on older firmware some mornings are not learned. Update the thermostat's firmware through ZHA.
- The option strings (`Schedule 1/2/3`, `Boost`, `Timer`, `Idle` and the day names) and entity types come from that ZHA support.
- If the wake-up start falls before midnight (an alarm less than the lead after 00:00, up to 3 hours with **Warm on time** on), the wake-up is skipped, because the fetched schedule would be for the wrong day.
- The State helper keeps the blueprint's working state as JSON with one-letter keys, so it fits in 255 characters: `f`, when it last fetched the schedule; `a`, when geofencing pre-heating started; `g`, each person's furthest distance from home; `d`, when today's morning plan was made; `r`, the routine's plan; and `l`, the learned warm-up time. Times are Unix epoch seconds.
- The routine's plan (`r`) records intent rather than temperatures: its kind (`k`: `m` for morning, `b` for bedtime or `e` for an early start), its start (`s`, when the heating starts) and wake (`w`, the alarm, or the start if someone got up first; for an early start, the period's usual start), and the Timer it last applied (`u`, when it should end, `t`, its temperature, and `p`, when it pressed the override Apply button). `x` is when it last ended its own Timer, and `c` is 1 once you cancel it that day. `d` is when a morning plan was last made, kept only on its own day, so a second alarm that day does not start a late hold once people are up, even if the first morning has ended or everyone went out. Unset fields are left out. A Timer or Boost only starts from Apply, so the running override is the routine's only while Apply was last pressed by the routine. Changing the target or period without applying does not change that. A plan only counts on its own day. Each run that plans the routine works out the current stage from that and today's periods for the active group, so follow-on stages (period 3 after an early start, period 2 after a late hold), restarts and group changes all use the same rule. A stage needs at least a minute. The routine steps aside whenever you take control, and carries on from its plan afterwards:
  - **Your own Timer or Boost** (you press Apply): left alone, and the routine carries on once it ends, whether it runs out or you press Exit.
  - **A temperature change from the climate control or on the thermostat:** its **Device work mode state** shows `Temporary_Manual` until the next period, and the routine applies nothing until it is back on `Schedule`.
  - **Device work mode set to Manual or Off:** the state shows `Manual` or `Off`, and the routine applies nothing until **Device work mode** is set back to Schedule.
  - **The thermostat restarting or dropping off:** the routine puts its Timer back on the next run.
  - **Pressing Exit on the routine's Timer** is the one way to cancel it: that routine does not start again the same day. Nobody home drops the plan. The helper holds JSON with one key per feature, so it is not specific to the routine.
- Without an awake sensor, anyone up during a late hold stays at period 1's temperature until the wake-up start. With one, the morning starts when it reports someone up.
- Someone counts as home when the home zone is occupied or any area's occupancy sensor is on, even one in the garden. While the home zone is not yet known, at startup, someone counts as home. The wake-up needs someone home, so a downstairs thermostat heats while people are still in bed upstairs. It cannot be limited to one room, so a spare bedroom thermostat sharing the same alarm sensor would also heat whenever someone is home.
- Occupancy for areas uses occupancy sensors (device class `occupancy`) only. For an area with only a motion sensor, create an occupancy sensor from it, for example a template binary sensor with a delay off.
- The trigger ids `early-alarm`, `late-alarm`, `getting-up`, `bedtime`, `override-ended`, `warmed`, `warming`, `further`, `period-2`, `early-start`, `catch-up`, `new-day`, `heading-home` and `geofencing-timeout` are fixed because the actions depend on them.

- Fetching the schedule selects today in the thermostat's **Schedule operating day** select, which replaces whatever day is shown for editing. So while the schedule is being edited (operating day or period entities changed in the last 5 minutes and after the blueprint's last fetch, and not as a burst), every run is deferred, with a note in its trace: no fetch, no routine stage and no schedule group change. A catch-up runs 5 minutes after the last change and picks the routine up from its plan. In the meantime a running Timer carries on, and if one ends the thermostat follows its own schedule. A restart or the thermostat rejoining changes half or more of them within 30 seconds, so it does not count as editing. Choosing a day and pressing **Schedule fetch** yourself can count as a burst too, so editing is detected from your first change after it. Unapplied edits left untouched for more than 5 minutes can be replaced by the next fetch.

### Known issue

On firmware 0x00001004 the thermostat setpoint can drop to 5 °C at 00:00 each night under the on-device schedule, even with a 16 °C period at 00:00. This is a firmware issue, also reported in [Koenkk/zigbee2mqtt#33317](https://github.com/Koenkk/zigbee2mqtt/issues/33317). Raising the Frost proof temperature might mitigate it, but this is unconfirmed and still to be tested.

## IKEA RODRET, SOMRIG, TRADFRI and STYRBAR controls

[![Open your Home Assistant instance and show the blueprint import dialog with a specific blueprint pre-filled.](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fjeverley%2Fhome-assistant-blueprints%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fikea_E1743-E2201-E2213-E2313_control-anything.yaml)

File: [`blueprints/automation/ikea_E1743-E2201-E2213-E2313_control-anything.yaml`](blueprints/automation/ikea_E1743-E2201-E2213-E2313_control-anything.yaml). Requires Home Assistant 2026.12.0 or later.

Runs your own actions when an IKEA remote's buttons are pressed, double pressed, held or released after a hold. It covers the on and off (or 1 dot and 2 dots) buttons of RODRET, SOMRIG and TRADFRI remotes, plus the left and right buttons of STYRBAR. Inspired by [damru's IKEA controls blueprint](https://github.com/damru/ha-blueprints).

- Pick each button by its button event entity, such as `event.bedroom_remote_on_button`. One automation can serve several remotes, and it keeps working if a remote is re-paired. ZHA creates these entities. Zigbee2MQTT does not by default.
- Actions can use `remote_area` for the area of the remote that was used, so one automation can control the room each remote is in.
- Remotes that report each press separately (RODRET, TRADFRI and STYRBAR) need **Use a virtual double press** turned on for a button before its double press action runs. A single press on that button then waits for its double press delay, in case a second press follows.
- Hold actions repeat every **Hold interval** while the button is held, up to **Max number of loops** times. Home Assistant ends every hold after 30 seconds.
- Each press runs on its own, so pressing another button or remote while a single press waits, or during a hold, does not cancel it.
- More quick presses after a double press are left unhandled, so three or more quick presses run the double press action once. Pause for the double press delay before pressing again.

Tests: [`tests/ikea_controls`](tests/ikea_controls/README.md).

## Dehumidifier control

[![Open your Home Assistant instance and show the blueprint import dialog with a specific blueprint pre-filled.](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fjeverley%2Fhome-assistant-blueprints%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fdehumidifier_control.yaml)

File: [`blueprints/automation/dehumidifier_control.yaml`](blueprints/automation/dehumidifier_control.yaml).

Controls a dehumidifier against a humidity target, which can come from a sensor that works out a changing target.

- **Setpoint:** sends the target to the dehumidifier as its setpoint. A change smaller than the **Minimum setpoint change** (2% by default) is held back, so a target that drifts by a percent or so does not send a command each time, which helps cloud-connected devices that can reject frequent commands and devices that beep on every change. A smaller change is still sent when the old setpoint and the new target fall on different sides of the dehumidifier's own reading, since the device compares the two to decide whether to dehumidify. Once the setpoint has been out of date for the **Small change settle time** (15 minutes by default), any held-back change is sent, even if the target keeps wobbling, so the setpoint never stays stale for long. With **Turn off below target** on, the setpoint is not updated while the room is drier than the target minus the deadband.
- **On and off:** turns the dehumidifier on once humidity has stayed at or above the target for the **Turn on delay**, and optionally off once it has stayed below the target minus the **Turn off deadband** for the **Turn off delay**. A **Current humidity sensor** can replace the dehumidifier's own reading, which reads drier while the compressor runs.
- **Doors and windows:** optionally turns it off while a door or window is open, or only when the outside air is wetter than inside, using inside and outside absolute humidity sensors.
- **Fan speed:** optionally lowers the fan speed during quiet hours or while the area is occupied. Without a fan, it turns the dehumidifier off at those times instead.
- **Recheck:** a fallback that rechecks whether it should be on once it has been off for the **Recheck interval**.

Tests: [`tests/dehumidifier_control`](tests/dehumidifier_control/README.md).
