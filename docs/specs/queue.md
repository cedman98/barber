# Queue spec

The behavioural contract for the Walk-in Queue and Squeeze-ins. Terms as in GLOSSARY.md. Builds on docs/specs/availability.md.

## Decided by Cedric (3 Dec 2026)

- Staff add every Walk-in (already a v1 decision) and pick the Barber for it.
- A Walk-in is entered with a name only. No phone, no Client record.
- There is one Queue per Shop.
- Staff decide when a Walk-in is served, including ahead of an Appointment. The system never blocks this; it only informs.

## Rules (proposed by Späti, approved by Cedric 3 Dec 2026)

### 1. A Walk-in
- Fields: name, Barber, Service, Shop, time added. Service is required, so the Queue can estimate times. The Barber's duration for the Service (with overrides) is copied when the Walk-in is added, as for Appointments.
- The Barber must offer the Service; staff-entry-only Services are allowed.
- The Barber can be changed while the Walk-in is waiting.

### 2. States
- **Waiting** → **In the Chair** → **Completed**.
- Waiting → **Left** (gave up before being served).
- Staff can undo the last step (for a mis-tap) within the same day: In the Chair back to Waiting, Completed back to In the Chair, Left back to Waiting. A Walk-in moved back to Waiting keeps its place in the Queue.
- Completed and Left are final otherwise.

### 3. Order
- The Queue is ordered by time added. Staff may move a Walk-in up or down.
- Each Barber serves their own Walk-ins in Queue order. Staff may start any Waiting Walk-in at any time; starting one that is not the Barber's first Waiting Walk-in is allowed without a warning.
- A Barber has at most one Walk-in In the Chair at a time. Starting a second one is refused until the first is Completed.

### 4. Estimates (counter screen only, never shown to Clients)
- For each Waiting Walk-in, an estimated start time: when its Barber is free, after the Walk-in In the Chair (remaining duration), the Walk-ins ahead of it for that Barber (their durations), and the Barber's Booked Appointments (which keep their times).
- A Walk-in In the Chair is expected to finish at its start plus its duration; if that has passed, it is expected to finish now.
- A Walk-in is only placed in a gap that is long enough for its Service, between Appointments (Booked ones only) and inside one Rota interval, not in a Closure or Absence; otherwise it moves to the next such gap.
- Estimates are exact minutes, not on the Start-time Grid. The Buffer does not apply to Walk-ins.
- Outside the Barber's Rota, the estimate continues at the Barber's next Rota interval the same day; if none, "not today".

### 5. Squeeze-in
- Starting a Walk-in whose Service would run past the start of the Barber's next Booked Appointment is a **Squeeze-in**.
- Staff see a warning with how many minutes it would overrun, and may go ahead. The Walk-in is then marked as a Squeeze-in.
- Starting a Walk-in that is not a Squeeze-in never warns, even outside the Rota (staff decide).
- Squeeze-ins never move or cancel the Appointment.

### 6. The day
- The Queue is per day. At the end of the day, Walk-ins still Waiting become Left and Walk-ins still In the Chair become Completed automatically (on the next read after midnight in the Shop's time zone; no background job needed).
- Walk-ins do not affect online Slots (availability spec, section 5).

### 7. Data
- Walk-in names are deleted after 30 days; the visit stays as an anonymous count (Barber, Service, date, outcome) for the Shop's own figures.

### 8. Tenant isolation
- As in the availability spec: one Shop's Queue never sees or affects another Shop's.

## Out of scope here
- Counter screen UI (its own step). Clients joining remotely, live wait times on the Site (v1 out of scope). Linking a Walk-in to a Client.