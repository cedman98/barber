# Online booking spec

The behavioural contract for a Client booking an Appointment on a Shop's Site, and for the Manage Link pages. Terms as in GLOSSARY.md. Builds on docs/specs/availability.md and docs/specs/clients.md. Flow decided by Cedric, 9 Dec 2026; details below proposed by Späti under that decision.

## 1. Who gets it
- A Shop has a Plan: Site Plan or Booking Plan. Only a Booking Plan Shop has booking pages; for a Site Plan Shop they do not exist (404) and the Site shows no booking buttons.

## 2. The flow
1. **Service.** The Shop's Services that have online Slots (not staff-entry-only), with price or price range and duration.
2. **Barber.** "Any Barber" first, then each Barber who offers the Service, in Display Order, with their price.
3. **Day.** The days within the Booking Horizon, each marked as having Slots or not.
4. **Slot.** The Slots of that day for that choice (availability spec, section 5).
5. **Details.** Name, phone, email (optional), how to be contacted (SMS or email), and an optional Appointment Note. A returning Client on a Verified Device sees their details filled in and skips step 6.
6. **Verification.** Enter the code, or open the emailed link (clients spec, section 3).
7. **Done.** The Appointment is made (`book_online`) and the Confirmation is sent. The page shows the Appointment and that a Message is on its way.
- The chosen Service, Barber and Slot travel with the Client through the steps; nothing is reserved before step 7. If the Slot is taken by then, the Client sees "just taken" with the nearest Slots and picks again (availability decisions, 3 Dec 2026).
- The Client may go back to any earlier step without losing what they entered.

## 3. Language and look
- German at the Shop's root, English under /en/, as the rest of the Site. The Client's language is stored on the Client and the Appointment, so Messages follow it.
- The pages use the Shop's design (its base template); the booking steps are shared across designs. They work on a phone first, and without JavaScript; HTMX only makes steps faster (ADR-0004).

## 4. Manage Link pages
- Opening a Manage Link shows the Appointment: Service, Barber, local date and time, price, the Shop's address and phone.
- Within the Cancellation Cutoff the Client can cancel (with a confirmation step) or reschedule (steps 3 and 4 of the flow for the same Service and Barber choice, then confirm). After the Cutoff the page says so and shows the Shop's phone.
- An invalid, ended or Cancelled link shows a plain "this link no longer works" page with the Shop's phone. It never reveals whether an Appointment exists.

## 5. Abuse limits
- Sending codes or links: at most 3 per phone per Shop per hour (clients spec) and at most 10 per device or IP address per hour across phones.
- Code entry: 5 wrong tries per code (clients spec).
- Behind our proxy the client address comes from the header the proxy sets (X-Real-IP), never from X-Forwarded-For. Every start attempt counts, including refused ones.
- The emailed link opens a page with one confirm button; only pressing it books, so mail scanners that open links cannot use them up.
- Every form has CSRF protection; no Client data appears in URLs other than the Manage Link token.

## 6. Privacy
- The pages say what is stored and why, link to the Shop's Datenschutz page, and ask for nothing beyond the clients spec.
- No tracking, no third-party scripts or fonts on booking pages.

## 7. Tenant isolation
- As in the availability spec: a Shop's booking pages only ever show and book that Shop's Services, Barbers and Slots, whatever ids are sent.
