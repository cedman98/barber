# Counter Screen spec

The behavioural contract for the Counter Screen: the pages staff use at the Shop on the Shop's own tablet or computer. Terms as in GLOSSARY.md. Builds on the availability, queue and clients specs. Scope decided by Cedric, 9 Dec 2026; details proposed by Späti under that decision.

## 1. Access
- Only Booking Plan Shops have a Counter Screen. It lives on the Shop's own domain under its own path.
- One shared Counter Login per Shop (a password; no per-Barber logins in v1). Operators set or change it in the admin; the password is stored only as a hash.
- After 10 wrong passwords within 15 minutes, login is refused for 15 minutes for that Shop and device.
- A login lasts 30 days on that device, then asks again. Logging out ends it.
- The Counter Login password has at least 10 characters and passes Django's password checks. Wrong-password counts survive restarts and are shared by all server processes.
- A Counter Login only ever sees its own Shop. It never reaches the internal admin.

## 2. Today
- One column per Barber who works that day (Rota) or has Appointments or Walk-ins that day, in Display Order.
- Each column shows the Barber's Rota intervals, Closures and Absences, Appointments (time, Service, Client name, Appointment Note, status, Staff Entry or online), and the Walk-in In the Chair.
- Staff can move to another day (previous, next, pick a date). Past days are read-only except for recording outcomes.
- The screen refreshes itself about every 30 seconds without losing what staff are typing.

## 3. Staff Entry
- A start time that does not exist on the local clock (the hour skipped in spring) is refused with a form error; in the repeated autumn hour the first occurrence is meant.
- Staff pick a Service, a Barber and any start time, optionally a Client (search by name or phone, or new with name and phone, or none) and an Appointment Note.
- Before saving, staff see every warning (availability spec, section 6). They confirm to save anyway, or change the entry. A double booking is refused, never confirmable.
- Rescheduling and cancelling by staff work the same way, from the Appointment. Staff are not bound by the Cancellation Cutoff.
- Messages follow the clients spec.

## 4. Outcomes
- A Booked Appointment that has started can be marked Completed or No-show. Before it starts, only Cancel is offered.
- An outcome can be corrected on the same local day (Completed and No-show swap, or back to Booked), not later.
- A "needs an outcome" list shows every Booked Appointment that has ended without an outcome, oldest first, across days.

## 5. Queue
- The Queue panel shows Waiting Walk-ins in order with their Barber, Service and estimated start (or "not today"), and who is In the Chair.
- Staff can add a Walk-in (name, Barber, Service), start, complete, mark as left, undo, move up or down, and change the Barber (queue spec).
- Starting a Squeeze-in shows the overrun in minutes and the Appointment it runs into; staff confirm or cancel.

## 6. Clients
- Search by name or phone. A Client page shows their details, upcoming and past Appointments at this Shop, and Client Notes.
- Staff can add, edit and delete Client Notes, and correct a Client's name and email. When staff change the email, the Client's channel becomes SMS (the new email is unproven); the Client can switch back by verifying online. Changing the phone is not offered (it is the Client's identity; a new phone is a new Client).
- Deleting a Client is done by an Operator on the Shop's request (clients spec, section 7), not on the Counter Screen.

## 7. Affected Appointments
- A banner shows how many Appointments no longer fit (availability spec, section 8) and links to a list with the reasons.

## 8. Look and language
- Made for a tablet held in landscape; works on a laptop. Large touch targets. German by default, English switchable.
- Server-rendered with HTMX (ADR-0004). No third-party resources.

## 9. Tenant isolation
- As everywhere: the Counter Screen of one Shop never shows or changes another Shop's data, whatever ids are sent.
