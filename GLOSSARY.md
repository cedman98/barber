# Barber

A subscription product for independent barbershops. It gives each shop a website that is personal to it, plus an optional booking system that the shop controls, with no marketplace in between.

## Language

### Parties

**Shop**:
A barbershop business that subscribes to the product. It is our paying customer.
_Avoid_: Customer, company, business, salon, tenant, user

**Client**:
A person who gets a service at a Shop. Clients belong to their Shop, never to us.
_Avoid_: Customer, user, guest

**Barber**:
A staff member at a Shop who performs services on Clients.
_Avoid_: Staff, employee, stylist, user

**Operator**:
A member of the Barber team who runs the platform and edits Shop content in the internal admin. Never a Barber or a Client.
_Avoid_: Admin, staff, user

### Product

**Plan**:
The subscription tier a Shop pays for monthly. There are two: the Site Plan and the Booking Plan.
_Avoid_: Tier, package, subscription level

**Site Plan**:
The Plan that gives a Shop its Site, fully hosted and maintained by us.
A Site Plan Shop has no booking pages.

**Booking Plan**:
The Site Plan plus Appointments, Walk-in handling, the Rota and a Client list.

**Site**:
A Shop's public website: its services and prices, opening hours, Barbers, gallery, location and contact buttons.
_Avoid_: Website, homepage, page

**Opening Hours**:
The days and times a Shop is open. Every Barber's Rota falls within them.
_Avoid_: Business hours

**Rota**:
The schedule of which Barber works which days and hours at a Shop.
_Avoid_: Shifts, schedule, timetable, time management

**Closure**:
A period when the whole Shop is shut outside its normal pattern, such as a public holiday.
_Avoid_: Holiday (ambiguous with Absence)

**Absence**:
A period when one Barber is off, such as sickness or holiday, while the Shop stays open.
_Avoid_: Leave, time off

**Service**:
Something a Shop offers, such as a skin fade or beard trim, with a default price and duration.
_Avoid_: Treatment, product, offering

**Staff-entry-only**:
A Service that can only be booked by Staff Entry. It appears on the Site but has no Slots.

**Display Order**:
The order in which a Shop lists its Barbers. It also settles ties when an Appointment with any Barber is assigned.

**Leaving Date**:
The date from which a Barber no longer works at a Shop. From that date on, they have no Rota and no Slots.

### Visits

**Walk-in**:
A Client visit that arrives without a prior reservation.

**Appointment**:
A Client visit reserved in advance for a specific time.
_Avoid_: Booking (when the visit itself is meant), reservation

**Queue**:
A Shop's ordered list of Walk-ins currently waiting to be served.
_Avoid_: Waitlist, line

**Waiting** / **In the Chair** / **Left**:
The states of a Walk-in before its outcome: in the Queue, being served, or gone without being served. A served Walk-in is Completed.

**Squeeze-in**:
A Walk-in that a Barber chooses to serve in a gap before an upcoming Appointment, overriding the Queue's normal estimate.

**Appointment Note**:
A free-text message a Client attaches to an Appointment for the Barber to read beforehand.
_Avoid_: Comment, message

**Booked**:
The state of an Appointment that has been made and has no outcome yet.

**Staff Entry**:
An Appointment that a Barber creates or moves at the Shop rather than a Client online. It may break the online rules, with a warning for each rule broken, but never double-books a Barber.

**Completed** / **Cancelled** / **No-show**:
The final outcome of every Appointment: served, called off by the Client or Shop, or missed without cancelling.

**Counter Screen**:
The pages staff use at the Shop, on the Shop's own tablet or computer, to see the day, make Staff Entries, run the Queue and look up Clients.
_Avoid_: Dashboard, backend, staff app

**Counter Login**:
The one shared password a Shop's staff use to open the Counter Screen. Set by an Operator.

**Verification**:
How a Client confirms who they are before booking online: a code by SMS or a link by email, by their choice.

**Verified Device**:
A device on which a Client has passed Verification in the last 90 days, so they can book again without it.

**Manage Link**:
A private link in every Message about an Appointment, through which the Client can see, cancel or reschedule it without an account.

**Message**:
An SMS or email the platform sends to a Client: a Confirmation, Change, Cancellation or Reminder.
_Avoid_: Notification (for the thing the Client receives), text

**Reminder**:
A Message sent 24 hours before an Appointment. Each Shop can switch Reminders off.

**Client Note**:
A Barber-written, internal note about a Client that persists across visits, such as preferred cut or style. Never shown to the Client in the product.
_Avoid_: Profile, comment

**Cancellation Cutoff**:
How long before an Appointment a Client can still cancel or reschedule it themselves. Each Shop sets its own.

**Booking Horizon**:
How far ahead a Client can make an Appointment online. Each Shop sets its own.

**Minimum Notice**:
The shortest time between now and the start of an Appointment a Client makes online. Each Shop sets its own.

**Slot**:
A start time offered to a Client for an Appointment with a given Service, either with a chosen Barber or with any Barber.
_Avoid_: Time slot, opening, availability (for a single time)

**Start-time Grid**:
The minutes past the hour on which Slots may start, such as every 15 minutes. Each Shop sets its own.

**Buffer**:
Minutes kept free between a Barber's Appointments when Clients book online. A Staff Entry may use them. Each Shop sets its own.
