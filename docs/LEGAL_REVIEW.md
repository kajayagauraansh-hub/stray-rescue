# Legal review brief

**Status: not reviewed by a lawyer yet.** This is a starting brief for a lawyer who practises
Indian law. It says what the app does today and lists the questions we need answered before
real people use it. Nothing here is legal advice; it was written by the developers to save
the reviewer time.

## What the app is

Stray Rescue is a free, non-commercial web app. Members of the public report an injured,
sick or abandoned animal (photo, map pin, description, mobile number). The app scores how
urgent it is with fixed rules and alerts nearby animal shelters and rescuers that an admin
has approved. A shelter can accept, decline or flag the report as fake. The reporter follows
progress on a private status link. There are no public user accounts, payments, adoption or
ads.

## What personal data it handles

| Data | From whom | Who can see it | Kept |
|---|---|---|---|
| Mobile number | Reporter (required) | Only the shelter that accepts the report, and admins | Indefinitely (no deletion yet) |
| Code texted to the number | App, to check the number | Nobody (only a hash is stored) | Indefinitely (no deletion yet) |
| Photo of the animal (may show people, homes, vehicles) | Reporter | Alerted shelters, admins | Indefinitely, on the server's disk |
| Exact location of the animal | Reporter | Alerted shelters, admins | Indefinitely |
| Free-text description | Reporter | Alerted shelters, admins | Indefinitely |
| IP address and phone number, as keyed hashes | Automatically | Nobody (used for rate limits) | Indefinitely |
| Shelter details: org name, contact person, phone, email, address, password hash | Shelter | Admins; the reporter sees only the org name after acceptance | Indefinitely |
| Event log (who did what, when; no phone numbers) | Automatically | Admins; used to improve the scoring later | Append-only, never deleted |

Other facts:

- Data is hosted on Supabase (Postgres) in the AWS Mumbai region (`ap-south-1`).
- Photos have their EXIF metadata (GPS, camera model) removed on upload.
- Alert emails are sent through Gmail and do not contain the phone number or exact location.
- Optional page translation loads Google's website translator, but only after the user picks
  a language; the page text is then sent to Google. Phone numbers, emails and names are
  marked so they are not translated.
- There is currently **no privacy notice, terms of use, consent checkbox, grievance contact or
  deletion process** in the app.

## Questions for the reviewer

### 1. Animal welfare law

- Is the notice in the report form an accurate summary of the **Animal Birth Control Rules,
  2023**? Current wording: healthy community dogs are sterilised, vaccinated and returned to
  their own area; please report only animals that are injured, sick, abandoned or vulnerable.
- Could the app be seen as helping the unlawful **removal or relocation** of community dogs?
  What should we add (wording, report categories, shelter rules) to prevent that?
- Do recent **Supreme Court and High Court orders on community dogs** change what the app
  may do or say, in particular in Delhi-NCR or other areas covered by specific orders?
- Under the **Prevention of Cruelty to Animals Act, 1960** and state rules, what should a
  shelter or rescuer be (registration, AWBI recognition) before we let them receive reports?
  Is our current check (admin approval, optional registration number) enough?
- Should the app tell reporters about any legal duty, or point them to official helplines?

### 2. Data protection (DPDP Act 2023 and DPDP Rules)

- Is the app a **Data Fiduciary**, and are Supabase, Gmail and Google Translate its **Data
  Processors**? What contracts or terms do we need with them?
- Which **lawful basis** applies to collecting a reporter's mobile number: consent, or a
  legitimate use? What must the **notice** say, in which languages, and does it need a
  checkbox?
- How long may we keep phone numbers, photos and exact locations? Proposal: delete or
  anonymise them 90 days after a report is closed. Is that reasonable?
- Photos may show **bystanders, faces, houses or number plates**. Do we need to blur them, warn
  reporters, or limit who sees photos further?
- What do we need for **user rights** (access, correction, erasure, grievance), a **grievance
  officer** contact, and **breach reporting**?
- Can the hashed IP addresses and phone numbers used for rate limiting be kept, and for how
  long?
- How should we handle reports sent by **children** (under 18)?

### 3. Platform and content

- Does the app count as an **intermediary** under the IT Act, 2000 and the IT (Intermediary
  Guidelines) Rules, 2021, given that it stores user photos and text? What does that
  require of us?
- What should the **terms of use** say about: no guarantee that an animal will be rescued, the
  shelters being independent, fake reports, and misuse of a reporter's phone number by a
  shelter?
- What is our **liability** if a shelter does not come, harms an animal, or misuses the
  reporter's number? Should shelters accept separate terms when they sign up?

### 4. SMS and email

- Before sending real verification codes by SMS: confirm what **TRAI's commercial
  communication rules (DLT registration)** require of us and the SMS provider.
- Do the alert emails to shelters need any particular content (sender identity, opt-out)?

## What we expect back

1. Corrections to the in-app notice and any new notices or consent wording.
2. A privacy notice and terms of use we can publish (or comments on our drafts).
3. A data retention period for each row in the table above.
4. A list of anything that must change in the app before launch.
