# Testing sanity dump

The status of every QA item, and a log of **every** full test run and every push. Keep it current: add a row to the
run log after each full `pytest` run, and to the push log after each push, merge or deploy, in the same commit as the
change (like `HANDOFF.md`). The QA PDFs themselves stay in the owner's Downloads, not in git.

Status words: **fixed** (code changed, test or browser check named) · **already ok** (it worked; nothing to change) ·
**not a bug** · **owner** (needs the owner: DNS, accounts) · **deferred** (after the finale, 13 Dec 2026).

## QA pass 3 (12 Dec 2026): `Bol-ke-Order_Detailed_QA_Report.pdf` + `qa anti.pdf`

Both files list the same 34 bugs (the second only as pictures). Branch `fix/qa-pass3-dec12`.
Tests: `tests/test_qa_pass3_dec12.py` (T). Browser: checked on a scratch DB with a test PIN (B).

| Bug | Pri | What the report said | Status | How it is checked |
|---|---|---|---|---|
| 01 | P0 | Tapping "Toor Dal 30kg" made 30 bag (pack size read as quantity) | fixed: `dialog._without_name` drops the item name and its pack size from the answer | T (4 cases) + B (3 bag kept) |
| 02 | P0 | deltaxtool.com dead; www has no redirect | **owner**: .com is not ours; www needs a DNS record before Caddy can redirect | none |
| 03 | P0 | "2 kilo Lux" saved in kg, so Tally/Busy left the order out | fixed: the app asks "bill carton mein banta hai. Kitne carton likhun?" | T |
| 04 | P1 | Broken or 50 ms audio gave 502 and a Retry that failed again | fixed: 422 `bad_audio` with a clear message; no Retry for 400/413/422 | T |
| 05 | P1 | Mic denied: the button stayed in "lock" | fixed: back to idle, toast says to type the order | B (mic blocked in the pane) |
| 06 | P1 | WhatsApp copy: date/time/phone became items | fixed: `transcript._WA_RE` (iPhone and Android formats) keeps the sender as the party | T (2 formats + API) |
| 07 | P1 | "Sharma ko 10 carton Lux mat bhejna" kept Lux | fixed: the quantity can sit anywhere before the item; the app says what was left out | T |
| 08 | P1 | "1 Jan 2020", "32 Dec" became item lines | fixed: a past or impossible date is dropped and Delivery is asked; a year ahead is kept | T |
| 09 | P1 | PIN: letters used up tries; lock gave no time | fixed: digits only checked on the phone; 429 has `Retry-After`, the page counts down | T + B |
| 10 | P1 | Parchi time in the phone's zone | fixed: shown in Asia/Kolkata | code read |
| 11 | P1 | Parchi printed white-on-black in dark mode | fixed: `@media print` sets the light colours | code read (print preview not run) |
| 12 | P1 | No way to dispatch without the mic | fixed: "Likh kar dispatch karo" box | B |
| 13 | P2 | Typed order with an empty box hung | fixed: "Pehle order likhein" | B |
| 14 | P2 | Home on a flow screen did nothing; /orders gave a JSON 404 | fixed: Home goes back (asks if unsaved); /orders etc. open that tab | T + B. Hardware back: **deferred** |
| 15 | P2 | The app flashed before the PIN page | fixed: page starts `locked` | B |
| 16 | P2 | PIN card cut off in landscape | fixed: the gate scrolls | code read |
| 17 | P2 | 320 px: toolbars overflow | fixed: toolbars wrap | B (320 px) |
| 18 | P2 | Same item twice (2 + 3 carton) silently 2 lines | fixed: a note "do baar suna ... kul 5 carton"; 1 + 1 already gave a note | T |
| 19 | P2 | Parties cannot be added/edited, no phone | **deferred** | none |
| 20 | P2 | Devanagari search finds nothing | **deferred** | none |
| 21 | P2 | CSV opens as junk in Excel; formula cells | fixed: UTF-8 BOM on every CSV. Formula escaping was **already ok** (`safe_cell`) | T |
| 22 | P2 | Double tap sent things twice | fixed: one request at a time for parse, answer, dispatch | B (double tap on dispatch) |
| 23 | P2 | Not installable (PWA) | **deferred** | none |
| 24 | P2 | Silence sent to Sarvam; short .ogg failed | fixed: silence skipped (volumedetect), 0.3 s padding | T |
| 25 | P3 | "#5" also found 25kg; no Cancelled filter | fixed: "#5" is order 5 only; Cancelled filter added | B |
| 26 | P3 | Browser's English "fill this field" on the PIN | fixed: `novalidate`, Hinglish messages | B |
| 27 | P3 | Accessibility: small targets | fixed: 44 px on touch screens. `lang`: kept as it is. Focus trap: **deferred** | code read |
| 28 | P3 | Old recordings kept in memory | fixed: the old blob URL is freed | code read |
| 29 | P3 | Empty clipboard pasted nothing silently | fixed: "Clipboard khaali hai" | code read |
| 30 | P3 | "Uploads: on" looked like a button | fixed: shown as plain status | code read |
| 31 | P3 | Baseline seconds not checked | **already ok** (`isFinite` and server check) | existing tests |
| 32 | P3 | "Peeche" lost answers silently | fixed: asks first if anything was answered or changed | code read |
| 33 | P3 | Busy XML breaks on Hindi or ₹ | **not a bug**: `xmlcharrefreplace` keeps them | T |
| 34 | P3 | New item form focused the name, not the code | fixed | code read |

Owner, from this report: the report has the **live shop PIN in plain text**. Do not share the report, and change
the PIN right after the finale.

## QA pass 4 (12 Dec 2026): `qa2.0.pdf` (15 bugs)

Branch `fix/qa-pass4-dec12`. Tests: `tests/test_qa_pass4_dec12.py` (T). Browser: scratch DB with a test PIN (B).
The report again has the **live shop PIN in plain text**: do not share it; change the PIN after the finale.

| Bug | Sev | What the report said | Status | How it is checked |
|---|---|---|---|---|
| 1 | Critical | deltaxtool.com / www.deltaxtool.com do not resolve | **owner** (DNS; .com is not ours) | none |
| 2 | Critical | The app heard its own "Haan pakka bolein" and saved / dispatched by itself | fixed: the app opens the mic only 0.8 s after its voice ends; an answer from a mic the app opened itself that has only words the app just said is not acted on ("Suna: ... shayad app ki apni awaaz thi"). A tap on the mic or button still works | B (echo check function). **Real phone on speaker not tested** |
| 3 | High | "nahi, aath carton" changed the wrong thing / "pehle se order mein hai" | fixed: after "Kis item...?", naming the item applies the 8 carton. Typed "nahi, aath carton" right after an item was already right. "8 carton Tata Tea" and "? carton Lifebuoy" could not be made again with typed text (likely heard by the mic) | T |
| 4 | High | "Speaker 1 00:03 ..." kept, "Tide 1kg" made a "1 kg ?" line | fixed: label + time on one line removed; a pack size right after its item is not a line | T |
| 5 | High | A dispatch cannot be undone | fixed: "↩ Galti se bheja? Wapas lo" after a dispatch, and "Aaj ka dispatch wapas lo" on the parchi (same day only; the last part only) | T + B |
| 6 | High | No Lock / Logout button | fixed: 🔒 in the header when the shop has a PIN (logout, back to the PIN page) | T + B |
| 7 | Medium | -5 dropped; 99999999 accepted; "10 December" accepted | fixed: a minus quantity keeps the item and asks how much; a day gone in the last 60 days asks for delivery and says why. 99999999 was **already asked** before saving ("bahut zyada") | T |
| 8 | Medium | A .txt upload said "Awaaz saaf nahi aayi" | fixed: "Sirf audio file daalein" before uploading | B |
| 9 | Medium | "Sahi tha" on a practice order said "Pilot mein gina" | fixed: "Order #N (practice): sahi tha" | B |
| 10 | Medium | Reload on Step 2 loses the order | fixed (warning): the browser asks before leaving with an unsaved order. Restoring the order after a reload: **deferred** | code read (the pane shows no such dialog) |
| 11 | Medium | PIN lock gone after a reload | fixed: the wait and the off button come back after a reload | B |
| 12 | Low | Parchi from Orders lit Home | fixed: Orders stays lit | B |
| 13 | Low | Empty search said "Abhi koi order nahi" | fixed: '"zzz" se koi order nahi mila.' | B |
| 14 | Low | Typed mode kept the "Call ka transcript" heading | fixed: "Order likho" | B |
| 15 | Low | Nested button in upload; 375 px row squeezed | upload: **already ok** (a label with a hidden file input, as suggested); 375 px: fixed, badges go under the text (row text 298 px) | B |

Flow doc differences (PIN dots, self pickup, "Thoda bheja", typed dispatch not in the doc): for the owner to update the doc.

## Run log (every full `pytest` run)

| Date | Branch | Commit | Result | Note |
|---|---|---|---|---|
| 12 Dec 2026 | `fix/qa-pass3-dec12` | on 90a4986, not committed | 636 passed, 1 failed | sugar test: expected change (BUG-03 now asks the unit); test updated |
| 12 Dec 2026 | `fix/qa-pass3-dec12` | on 90a4986, not committed | 658 passed, 4 failed | 3 CSV header tests (new BOM) and `/docs` hit the new path redirect; fixed |
| 12 Dec 2026 | `fix/qa-pass3-dec12` | on 90a4986, not committed | **662 passed** | all green |
| 12 Dec 2026 | `fix/qa-pass3-dec12` | on 90a4986, not committed | **662 passed** | after the docs; ready to commit |
| 12 Dec 2026 | `fix/qa-pass4-dec12` | on 3a75b7b, not committed | 289 passed, 1 failed (stopped at first) | dispatch lines showed the new line index; hidden |
| 12 Dec 2026 | `fix/qa-pass4-dec12` | on 3a75b7b, not committed | 661 passed, 1 failed | "3 december" test assumed next year; now uses a month ahead |
| 12 Dec 2026 | `fix/qa-pass4-dec12` | on 3a75b7b, not committed | **678 passed** | all green |

## Push log (every push, PR, merge, deploy)

| Date | Branch | Commit | What | Tests before |
|---|---|---|---|---|
| 12 Dec 2026 | `fix/security-dec12` | 90a4986 (PR #63) | merged and deployed to the VPS (before this dump) | 637 |
| 12 Dec 2026 | `fix/qa-pass3-dec12` | c36ba2f | pushed, PR #64 opened (not merged) | 662 |
| 12 Dec 2026 | `fix/qa-pass3-dec12` | c36ba2f | **deployed to the VPS from the branch** (owner asked; not merged). Live check: `app.js?v=42`, `style.css?v=29`, `/orders` → `/#orders`, `/docs` 404, `/api` 401 without PIN, container healthy | 662 |
| 12 Dec 2026 | `fix/qa-pass3-dec12` → `main` | PR #64 merge | CI passed (pytest + compose); merged on the owner's ask; VPS switched back to `main` and rebuilt | 662 (local and CI) |
| 12 Dec 2026 | `fix/qa-pass4-dec12` | 543f93b | pushed, PR #65 opened; CI passed (pytest + compose) | 678 |
| 12 Dec 2026 | `fix/qa-pass4-dec12` → `main` | PR #65 merge | merged on the owner's ask; VPS pulled `main` and rebuilt | 678 (local and CI) |
