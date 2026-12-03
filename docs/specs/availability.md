# Availability spec

Status: agreed with the team on 2026-11-25. This is the behavioural spec for the Rota, Closures, Absences, Slots and Appointment timing. `test-writer` writes tests from it, `implementer` makes them pass, and a human reviews the tests (CLAUDE.md, non-negotiable 2).

Terms are used as defined in [GLOSSARY.md](../../GLOSSARY.md). This spec says *what* must happen, not how the code is shaped; the public interface the tests call is fixed in the test-writer's brief.

Out of scope here: the Walk-in Queue and Squeeze-ins (own spec), Client identity and confirmation messages, UI.

## 1. Time

- Every Shop has a **time zone** (default `Europe/Berlin`). All local dates and wall-clock times below are in the Shop's time zone.
- Opening Hours, the Rota and the start-time grid are **local wall-clock times**. Appointments, Closures and Absences are stored as **exact moments** (time-zone aware).
- **Durations are real elapsed minutes.** A 60-minute Service is 60 minutes long even across a daylight-saving switch.
- **Daylight-saving rules:**
  - A local time that doesn't exist (spring forward, 02:00–02:59) is never a Slot.
  - A local time that happens twice (fall back, 02:00–02:59) is read as its **first occurrence**, both as a Slot and as an interval boundary. The second occurrence is never offered as a Slot.
- All intervals are **half-open**, `[start, end)`. Touching intervals don't overlap: an Appointment ending at 10:30 and one starting at 10:30 are fine together.

## 2. Shop settings

| Setting | Default | Notes |
|---|---|---|
| Time zone | `Europe/Berlin` | |
| Start-time grid | 15 minutes | Must divide 60: 5, 10, 15, 20, 30 or 60. |
| Buffer | 0 minutes | Kept between Appointments, online only (see 5). |
| Minimum Notice | 60 minutes | Counted to the minute from now. |
| Booking Horizon | 42 days (6 weeks) | Counted in whole local days. |
| Cancellation Cutoff | 24 hours | Real elapsed time before the Appointment's start. |

## 3. Rota

- Each Barber has a **weekly pattern**: for each weekday, zero or more intervals of local times. A gap between two intervals on the same day is a break; there is no separate break concept.
- A pattern has a **start date**. On a given date, the pattern in effect is the one with the latest start date on or before it. A new pattern never changes earlier dates.
- **Every Rota interval must lie entirely within one Opening Hours interval on the same weekday.** A Rota that doesn't is rejected when it's saved.
- Intervals of one Barber's pattern on the same weekday must not overlap.
- A Barber can have a **leaving date**. From that date on, they have no Rota and get no Slots.
- There are no one-off extra working times in v1. Staff can still enter Appointments outside the Rota (see 6).

## 4. Closures and Absences

- A **Closure** has a start and an end (exact moments). It can be part of a day, a whole day or many days. During a Closure, no Barber at the Shop gets Slots.
- An **Absence** has a Barber, a start and an end, with the same range of lengths. During an Absence, that Barber gets no Slots.
- Neither ever cancels or changes an existing Appointment (see 8).

## 5. Slots (online)

**Eligible Barber.** For a Service on a date, a Barber is eligible if:
- they haven't left by that date (3)
- they offer the Service (no "doesn't offer it" override)
- the Service isn't marked staff-entry-only. A staff-entry-only Service has no online Slots at all, but still appears on the Site.

**Barber's duration and price.** Use the Barber's override if one exists, and otherwise the Service's default.

**A start time `t` is a Slot for an eligible Barber** when all of these hold:

1. `t`'s local wall time is on the grid, aligned to the clock. With a 15-minute grid that means :00, :15, :30 or :45 past the hour, whatever time the Rota interval starts.
2. `[t, t + duration)` lies entirely inside **one** Rota interval in effect on that date. It may not run into a break or past the end of the interval.
3. `[t, t + duration)` lies inside the Opening Hours. This follows from rule 3's check, but it still holds if the Opening Hours were later narrowed.
4. `[t, t + duration)` doesn't overlap any Closure, or any Absence for that Barber.
5. `[t − buffer, t + duration + buffer)` doesn't overlap any of that Barber's non-Cancelled Appointments. **The buffer only separates Appointments.** It may run past the end of a Rota interval, into a break, or into a Closure or Absence.
6. `t ≥ now + Minimum Notice`. The boundary itself is a Slot.
7. `t`'s local date is no later than today's local date + Booking Horizon. The last day counts in full.

**"Any Barber".**
- `t` is a Slot for "any Barber" if it's a Slot for **at least one** eligible Barber, each with their own duration.
- The Barber is assigned **when the Client confirms**, not when the Slots are listed. The assignment goes to the Barber, among those for whom `t` is still a Slot at that moment, with the **fewest booked minutes on that local date**. Booked minutes are the total duration of their non-Cancelled Appointments that day, including staff-entered ones.
- Ties go to the Shop's Barber display order, and then to the oldest Barber record, so the result is always deterministic.
- Service lists show the default price when every Barber offering the Service charges the same, and otherwise the range from lowest to highest (for example "€25–30"). The confirmation shows the exact Barber and price.

**Walk-ins.** Slots ignore the Queue completely.

## 6. Staff-entered Appointments

Staff at the counter may create or move an Appointment that breaks any of these rules, and see a **warning naming each rule broken**:
- the grid
- the Minimum Notice
- the Booking Horizon
- outside the Rota or the Opening Hours
- during a Closure or Absence
- inside the buffer
- with a Barber who doesn't offer the Service
- a staff-entry-only Service (this one is allowed with no warning)

The one thing staff can never do is a **double booking**: two non-Cancelled Appointments for the same Barber whose service times `[start, start + duration)` overlap. The buffer doesn't count towards a double booking. The database enforces this rule, so it holds even when two requests race.

## 7. Life of an Appointment

- **Online creation:**
  - An online Appointment exists only once the Client has confirmed it (with a code or link). Nothing holds the Slot before that.
  - At confirmation, the Slot is checked again under 5. If it's no longer free, nothing is created; the Client is told the time was just taken and shown the nearest free Slots.
  - Of two Clients confirming the same Slot at the same time, **exactly one** succeeds.
- **Cancelled:** frees its time immediately. The time is offered online again if it passes 5.
- **Completed and No-show:** keep occupying their time; they are recorded after the fact.
- **Rescheduling:** changes the **same** Appointment, keeping its Appointment Note and history. The new time is checked as if it were new (5 online, 6 for staff), ignoring the Appointment's own current time.
- **Cancellation Cutoff:**
  - A Client may cancel or reschedule online while `now ≤ start − Cutoff`.
  - After that, they must contact the Shop.
  - Staff aren't bound by the Cutoff.

## 8. Changes that affect existing Appointments

Nothing is ever cancelled or moved automatically. On request, the Shop can see every future non-Cancelled Appointment that no longer fits. That means any Appointment that:
- falls outside its Barber's Rota in effect on that date (for example after a pattern change)
- falls outside the Opening Hours
- overlaps a Closure
- overlaps its Barber's Absence
- falls on or after its Barber's leaving date
- is for a Service its Barber no longer offers

## 9. Tenant isolation

Slots, assignment and the double-booking check for one Shop only ever consider that Shop's Barbers, Rota, Closures, Absences and Appointments. Another Shop's Appointment at the same time never blocks a Slot.

Passing another Shop's Barber or Service into any availability or booking function fails closed with an error (`WrongShop`); it never returns another Shop's data or creates a mixed-Shop Appointment.

## Decisions added 3 Dec 2026

- A Client confirming a time that is not, or is no longer, a Slot (taken, off the Start-time Grid, in a break, a staff-entry-only Service) gets the same "just taken" answer with the nearest free Slots: up to 3 before and 3 after on the same day, for the same Barber choice. The list may be empty.
- When a Client books with any Barber and the assigned Barber is taken at the moment of confirmation, the booking is retried with the next eligible Barber (same rule as at assignment). Only when every Barber is taken does the Client get "just taken". A Staff Entry never retries: it is refused as a double booking.
- The Start-time Grid must divide 60 (for example 5, 10, 15, 20, 30); a Shop with any other value fails validation.
- Only a Booked Appointment can be cancelled or rescheduled, by a Client or by staff. Completed, No-show and Cancelled Appointments are final; a way to reopen one may come later.
- The Buffer holds under concurrency too: two Clients confirming at the same moment can never leave less than the Buffer between a Barber's online Appointments.

## 10. Examples for tests

**Fixture shop:** time zone Europe/Berlin, grid 15, buffer 0, Minimum Notice 60, Booking Horizon 42, Cutoff 24 h.

| Item | Details |
|---|---|
| Opening Hours | Mon–Sat 09:00–19:00, closed Sunday |
| Barber Ali (display order 1) | Rota Mon–Fri 10:00–14:00 and 15:00–19:00 |
| Barber Ben (display order 2) | Rota Mon–Sat 09:00–17:00 |
| Service "Skin fade" | 30 min, €25. Ben's override: 45 min, €30 |
| Service "Beard trim" | 15 min, €12. Ali doesn't offer it |
| Service "Colour" | 90 min, staff-entry-only |

Unless stated otherwise, now is Mon 2027-03-01 08:00 and the date asked about is Mon 2027-03-08.

| # | Setup | Expected |
|---|---|---|
| 1 | Skin fade, Ali | Slots 10:00…13:30 and 15:00…18:30 every 15 min. Not 13:45 (would run into the break) and not 18:45. |
| 2 | Skin fade, Ben | 09:00…16:15 (16:15 + 45 = 17:00). Not 16:30. |
| 3 | Ali's Monday interval starts 10:10 | First Slot 10:15. |
| 4 | Buffer 5; Ali has 10:00–10:30 | Next Slot 10:45 (10:30 isn't one). 13:30 is still a Slot (the buffer may pass the interval end). |
| 5 | Buffer 5; Ali has 11:00–11:30 | 10:30 isn't a Slot (its buffer reaches 11:05); 10:15 is. |
| 6 | Buffer 0; Ali has 10:00–10:30 | 10:30 is a Slot (touching is fine). |
| 7 | Now Mon 2027-03-08 10:20 | Ali's earliest Slot 11:30 (now + 60 = 11:20). With now 10:30: 11:30 is a Slot (boundary). |
| 8 | Today 2027-03-01 | 2027-04-12 has Slots all day; 2027-04-13 has none. |
| 9 | Closure Wed 2027-03-10 from 14:00 to end of day | Ali has no Slots from 14:00 on. Ben's last Skin fade Slot is 13:15. |
| 10 | Absence for Ben, Tue 2027-03-09 10:00–12:00 | Ben's Skin fade Slots are 09:00, 09:15, then 12:00…16:15. Ali is unaffected. |
| 11 | Any Barber, Skin fade, Sat 2027-03-13 | Only Ben's Slots (09:00…16:15); assigned to Ben. |
| 12 | Any Barber, Skin fade, Mon 10:00, no Appointments | Assigned to Ali (tie → display order). |
| 13 | Same, Ali has 60 booked minutes that day, Ben 0 | Assigned to Ben. |
| 14 | Any Barber, Skin fade, Mon 09:00 | Slot exists (Ben); assigned to Ben. |
| 15 | Any Barber, Beard trim | Only Ben is ever eligible. |
| 16 | Skin fade price display | "€25–30"; Beard trim shows "€12". |
| 17 | Colour | No online Slots. Staff can enter Ali at 10:00 with no warning. |
| 18 | Ali has 10:00–10:30 | Staff entry for Ali at 10:15 is rejected (double booking). At 10:30 it is allowed. With buffer 5, staff at 10:30 is allowed with a buffer warning. |
| 19 | Two Clients confirm Ali 10:00 at the same time | Exactly one Appointment exists; the other gets "just taken" with the nearest Slots. |
| 20 | Any Barber Skin fade 10:00 listed; Ali's 10:00 is taken before confirmation | Confirmation assigns Ben. If both are taken, "just taken". |
| 21 | Staff enters Ali Sat 2027-03-13 10:00 | Allowed with an "outside Rota" warning. |
| 22 | Ali's 10:00 Appointment is Cancelled | 10:00 is a Slot again. |
| 23 | Ali's 10:00–10:30 is rescheduled to 10:15 | Allowed (its own old time is ignored). Its Appointment Note is kept. |
| 24 | Appointment Tue 2027-03-09 10:00 | Client cancel at Mon 2027-03-08 10:00 is allowed; at 10:01 it's refused. Staff cancel at 10:01 is allowed. |
| 25 | Appointment Mon 2027-03-29 10:00 (after spring forward) | Stored as 08:00 UTC; Mon 2027-03-22 10:00 is 09:00 UTC. Online cancel is allowed until Sun 2027-03-28 10:00 local, 24 real hours before. |
| 26 | DST fixture: Opening Hours Sun 00:00–06:00, Rota Sun 01:00–04:00, grid 30, Service 60 min | On Sun 2027-03-28: Slots 01:00, 01:30, 03:00 (02:00 and 02:30 don't exist; 01:30 ends at 03:30 local). |
| 27 | Same fixture, Sun 2027-10-31 | Slots 01:00, 01:30, 02:00 and 02:30 (first occurrence), then 03:00. 03:30 is not a Slot. The interval is 4 real hours long. |
| 28 | Ali's Rota is saved as Sat 08:00–12:00 | Rejected (Opening Hours start at 09:00). |
| 29 | New pattern for Ali from 2027-03-15: Mon 12:00–19:00 | Mon 03-08 uses the old pattern; Mon 03-15 the new one. An existing Ali Appointment Mon 03-15 10:00 still exists and is listed as affected (8). |
| 30 | Ali's leaving date is 2027-03-20 | No Ali Slots from 03-20; Ali's Appointments from then on are listed as affected. "Any Barber" Slots after that date come from Ben only. |
| 31 | Closure added over an existing Appointment | The Appointment is unchanged and listed as affected. |
| 32 | Shop B has a Barber with an Appointment Mon 10:00 | Shop A's Slots and the double-booking check are unaffected. |

## Deferred, on purpose

- One-off extra working times.
- Alternating-week Rota patterns.
- A buffer per Service.
- More than one Service per Appointment.
- Chairs as a limited resource.
- Overlapping Services for one Barber.
- How the Queue interacts with Appointments (own spec).
