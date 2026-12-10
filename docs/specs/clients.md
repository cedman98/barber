# Clients, Verification and Messages spec

The behavioural contract for Clients, how they identify themselves, Client Notes, the Manage Link, outgoing Messages and deleting Client data. Terms as in GLOSSARY.md. Decided by Cedric, 9 Dec 2026.

## 1. Client
- A Client belongs to exactly one Shop and is never linked across Shops (ADR-0005).
- Required: name and phone. Optional: email. The phone is stored in international format (E.164); numbers without a country code are read as German.
- The same phone at the same Shop is the same Client. The same phone at two Shops is two unrelated Clients.
- A Client chooses how they hear from the Shop: SMS or email. Email can only be chosen when an email address is given.
- Collect nothing else (GDPR, CLAUDE.md).

## 2. Appointments and Clients
- Every online Appointment has a Client.
- A Staff Entry may have a Client (found by phone or created with name and phone) or none.
- Walk-ins are never linked to Clients (Queue spec).

## 3. Verification
- A Client confirms who they are before an online Appointment is made: a 6-digit Verification Code by SMS, or a link by email, by the Client's choice.
- A code is valid for 10 minutes and allows 5 wrong tries; after that a new code is needed. A new code makes the previous one invalid.
- At most 3 codes or links per phone per Shop per hour.
- Codes and link tokens are stored only as hashes.
- On success the Client is found by phone (and their name, email and choice updated) or created.
- A link by email proves the email, not the phone. So: a phone that is new at the Shop may verify by email. An existing Client may verify by email only with the email already on file; otherwise they need the SMS code. Changing an existing Client's email or channel needs the SMS code. (Decided 9 Dec 2026, review finding.)
- A Client records whether their phone has ever been proven by an SMS code. Messages about a Staff Entry go to a Client's email only if their phone has been proven by SMS; otherwise they go by SMS. (Someone could otherwise verify a stranger's new phone with their own email and receive the Manage Links for Appointments staff later make for that stranger.) Messages about an online Appointment follow the channel of whoever booked it.
- The device is then a Verified Device for 90 days: a returning Client on it skips Verification. The device token is stored only as a hash.

## 4. Manage Link
- Every Message about an Appointment carries a private Manage Link for that Appointment.
- Through it the Client can see the Appointment, and cancel or reschedule it within the Cancellation Cutoff (availability spec, sections 6 and 7). No account and no Verification needed.
- The link stops working once the Appointment has ended, is Cancelled, or has an outcome. The token is stored only as a hash.

## 5. Messages
- Sent to the Client's chosen channel:
  - Confirmation when an Appointment is made (online or Staff Entry with a Client).
  - Change when it is rescheduled, by either side.
  - Cancellation when it is cancelled, by either side.
  - Reminder 24 hours before the start. Each Shop can switch Reminders off. No Reminder for Appointments made less than 24 hours ahead.
- Every Message is in the language the Client used (German or English) and names the Shop, Service, Barber, local date and time, and the Manage Link.
- All sending goes through one notification interface (ADR-0006). Until providers are chosen, a test backend records Messages instead of sending them.
- A Message that fails to send is retried; failure never undoes the Appointment. A Message is not retried once it is useless: a Verification Message after its code or link has expired, a Message about an Appointment that is no longer Booked or has started.
- Stored Messages never contain a raw Verification Code, verification link or Manage Link: the stored body has them blanked out; only the backend receives the real text.
- A Reminder follows a rescheduled Appointment: after a reschedule a new Reminder is due for the new time, even if one was sent before. "Made at least 24 hours ahead" counts from the last change.

## 6. Client Notes
- Staff can add, edit and delete Client Notes. They are internal and never shown to the Client, but written as though the Client could read them (CLAUDE.md).

## 7. Deleting Client data
- A Client with no Appointment in the last 24 months (and created more than 24 months ago) is deleted with their Client Notes and Verified Devices. Their Appointments stay, without the Client.
- A Shop can ask for one Client to be deleted at any time; the same applies.
- Deleting a Client, by any route (admin, retention, code), also deletes their Messages, their pending Verifications and Verification Messages sent to their phone or email, in one transaction.
- Manage Links of Appointments that have ended or been deleted are deleted by the daily run.
- Every Message is deleted 90 days after it was created, whoever it was for.
- Phones entered by staff (admin, Staff Entry) are normalised the same way, so one person is never two Clients.
- Deleting runs daily for all Shops (scheduled with production).

## 8. Tenant isolation
- As in the availability spec. A Verification, Verified Device or Manage Link from one Shop never works at another Shop.
