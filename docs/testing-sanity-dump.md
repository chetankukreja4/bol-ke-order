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

## Pre-finale checks (12 Dec 2026, night): partial dispatch, Busy / Tally

Branch `fix/finale-checks-dec12`. Plan and results also in `docs/finale-plan.md`, section 6.

| Check | Result | How |
|---|---|---|
| Partial dispatch: part, wrong amounts refused, second part, Undo of the last part only, rest by typed dispatch, "Baaki maal nahi jaayega", parchi, WhatsApp text, loading report | pass | B (scratch DB, test PIN) |
| Dispatch "Pakka?" box emptied when the app's own mic gave nothing (mic off or silence): the Haan / Cancel buttons were gone | **fixed** (empty interim keeps the box), `app.js?v=44` | B |
| Busy XML, Tally XML, previews, loading report: same orders on the 11 Dec checked code (72f2aae) and now | **byte-for-byte the same**; Busy CSV differs only by the BOM (QA pass 3) | script on both versions |
| Partial maal billed as sent; practice and cancelled left out | pass | same script |
| Imports (Busy demo .DAT, shop accounts .DAT, Tally masters, Tally Master.xml, pipe CSV, Excel template): previews and commits | same results as 11 Dec code; Busy bill after a Busy import and Tally bill after a Tally import both work | same script |
| "gold wala lux" (an Excel-added "Lux Gold") made Lux Soap without asking (old bug, not from 12 Dec changes) | **fixed**: the same words in another order count as that name | T |
| Real import into Busy 21 / TallyPrime software | not repeated: the files are byte-for-byte those imported on 10-11 Dec; the demo companies stay clean | none |

## Owner's PDF ideas, built (12 Dec 2026, night): kirana list, questions by voice, voice turn, draft restore

Branch `fix/finale-checks-dec12` (same as the checks above). From the owner's "Finale Evaluation & Strategy" PDF (live test of deltaxtool.online) and `docs/finale-plan.md` section 7.

| Check | Result | How |
|---|---|---|
| Auto mic behind an open "Kisi item se jodo" / "Naya item" box (live test: "Haan" linked Tata Tea) | **fixed**: the box stops voice and mic; `listenAfterSpeech` never opens a mic behind an open dialog (0 calls with a box open, 1 without) | B |
| Unknown word answered with three far items ("Haldiram Bhujia matlab Aashirvaad Atta, Tata Tea, Toor Dal?") | **fixed**: "unknown" says "list mein nahi mila", no names; "unsure" still offers close names | T, B |
| Big kirana list, 208 items (app/kirana_items.py) | every spoken name finds its own item; generic words of 2+ brands ask ("Kaun sa doodh brand?"); 20+ off-script kirana orders right | T, B |
| An old database of the 20 samples (the scratch DB, like live) | got the list once, sample items joined their groups; a shop's own list is not touched | T, B |
| "Hide and Seek", "Head and Shoulders", "Glow and Lovely" split at "and" into two lines | **fixed**: "and" inside a known name is kept | T |
| Demo chips and `demo.cmd` orders on the big list | all need no question (brand words added: Aashirvaad atta, basmati chawal, Amul ghee, Tata chai) | T |
| Busy / Tally bills of new items after `demo.cmd` setup | billed (Red Label, Lay's, Hide & Seek); master files made in Downloads; imported into the Tally demo company (208 stock items, checked over Tally's port 9000); and into the Busy demo company COMP0002 (existing masters not modified; item list 208). A bill of new items (Red Label, Lay's, Hide & Seek for Gupta Kirana) imported into Busy and shown in Busy's sales list with the right quantities; only with "Add New Voucher" ticked (without it Busy says "Successfully" and adds nothing); the test bill was then deleted. The same order imported into Tally (Import → Transactions): Day Book shows Gupta Kirana, 3 items, the demo rates, ₹9,100; then deleted (0 vouchers left, checked over port 9000). Then the whole flow through the app UI (demo.py app, typed order since the pane has no mic → Haan pakka → Orders "Aaj ke Busy bills" / "Aaj ki Tally bills" files): Busy bill 1/2026-27 Sharma Traders with Amul Butter 5, Clinic Plus 2, Head & Shoulders 3 Ctn; Tally Sales 6, ₹24,575. Found: after the Busy download the Tally box showed 0 (one bill file per order). **Changed (owner):** Busy and Tally files are counted apart (`tally_billed`, `tally_billed_at`); checked in the browser: after the Busy file the Tally box shows the order; "Aaj ki Busy CSV" renamed "Aaj ki sheet (Excel)" (375px fine). Both test bills then deleted (Busy: no voucher in series Main; Tally: 0 vouchers over port 9000) | T |
| Bol-ke-Poochho: pending, a party's order (gone / part / waiting), loading today / kal, orders today, two Sharmas, Devanagari; an order with a quantity never taken for a question | pass; answer shown on the order page and spoken | T, B |
| "App bol rahi hai" / "Ab boliye" strip; mic level bar | pass; the strip first stayed stuck after a box stopped the voice: **fixed** (cleared in `stopSpeaking`); moved into the top bar (it covered the tabs) | B (desktop, 375px) |
| Draft on "Order check karo" after a reload (QA report 4, bug 10) | restored with a toast; not after save | B |

## Master Audit v3 + demo rehearsal (12 Dec 2026, night)

| Point (owner's audit) | Status |
|---|---|
| Slide 3 example skipped the oil question; "nahi, aath carton" then changed the oil | Deck now: "Lux" → "Kaun sa tel brand?" → "Fortune" → "nahi, Lux aath carton" (checked in the app: Lux 8, Fortune 5, ready) |
| Slide 13: after a parso order, "aaj kitne order baaki hain?" said "Sab chala gaya" | Fixed in `ask._pending`: names the later orders; test |
| Slide 5: "Rooh Afza" asked "Maaza, Colgate Toothbrush, Bru?", "Fevicol SH" asked "Fevikwik, Wheel, Mortein?" | Fixed in `matcher` (`_sounds_like`): nothing unrelated, "list mein nahi mila"; "colget", "britania", "papdi" keep their real matches; test |
| Poochho chips on Home | Added (3 chips, 44px), checked at 375px |
| Voice pill over the header's mic pill on a phone | Moved to the bottom on phones; desktop unchanged |
| Link dialog checkbox with no gap | `.dlg label.check` flex, 10px measured |
| demo-script "524 tests" | 695 (also README 360 → 695, finale plan 679 → 695) |
| Both deck PDFs rebuilt | Designed 13 pages, text 8 pages |
| Broken links | All local links in docs and deck exist; product and source links 200; only the old Render link is dead (marked old) |
| `demo.cmd` rehearsal | `scripts/demo.py` on port 8000, fresh data, 4 checks `[ok]`; demo script parts 1-4 through the app, every answer as written; Busy file 2 bills (qty 8/5/4/2, 01-04-2026, Local-18%), Tally file 2 vouchers at demo rates; not imported this time (would leave bills to delete) |

## Action Plan v2, rest (12 Dec 2026, night)

| Action | Status |
|---|---|
| 1 WEAK threshold (gibberish → 3 guesses) | Done in PR #68 as `_sounds_like` (a word said must sound like the item) |
| 2 Part dispatch by voice | Built; browser (375px, typed in Dispatch): "Order 5 mein se 1 carton Tata auto se gaya" and "... 2 carton Maggi tempo se gaya" read back what goes and what stays, pakka sends only that (order stays pending, left 5 / 1), Undo restores it; 6 tests |
| 3 Poochho wording + chips | Done in PR #68 |
| 4 Items 375px, pill, checkbox | Pill and checkbox in PR #68; every tab measured at 375px: page width 375, nothing past the edge (Items with 208 items) |
| 5 Under the hood | Footer `<details>`, checked at 375px |
| 6 Version, tests, deploy | `app.js?v=49`, `style.css?v=34`; 701 passed |

## Second `demo.cmd` rehearsal + console 401 (12 Dec 2026, evening)

| Check | Result |
|---|---|
| Demo script 1-4 through the app (fresh `demo.py`, PR #69 code) | Every answer as written; #6 ABC, #7 Jain saved; "Order 6 gaya" dispatches; "ABC ka maal gaya" after that picks #5 (the only open ABC order) |
| Part dispatch by voice | "Order 5 mein se 2 carton Maggi tempo se gaya": read-back with the balance, order 5 stays pending (5 / 1 left) |
| Bill box | Busy and Tally: orders 6, 7 (seed orders are practice orders, never billed: so order 5's part is not in it, by design) |
| 375px | Chip answers, every tab 375 wide, no console error |
| Busy import (COMP0002) | "Sale : 2", Add New Voucher ticked, "imported Successfully"; Sales list: 1/2026-27 ABC Traders Lux 8, Fortune 5; 2/2026-27 Jain Brothers Colgate 4, Parle-G 2 |
| Tally import (folder 100000) | "Import completed successfully"; Day Book: Sales 7 ABC Traders 1,675.00, 8 Jain Brothers 3,050.00 |
| Left in the demo companies | Busy 1 and 2/2026-27, Tally Sales 7 and 8 (owner decides) |
| Live report: 401 + password-form warning on the PIN screen | Fixed (`/api/session`, hidden username); PIN server: only `/api/session 200` before the PIN |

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
| 12 Dec 2026 | `fix/finale-checks-dec12` | on c334c30, not committed | **679 passed** | dispatch box fix, word-order match fix, new test |
| 12 Dec 2026 | `fix/finale-checks-dec12` | not committed | **693 passed** | PDF ideas: kirana list, Poochho, mic/voice fixes, draft restore |
| 12 Dec 2026 | `fix/finale-checks-dec12` | not committed | **693 passed** | Busy and Tally bill files counted apart; CSV buttons renamed |
| 12 Dec 2026 | `docs/deck-and-deploy-66` | on c1e0e58, not committed | **693 passed** | finale deck updated (13 slides); docs only |
| 12 Dec 2026 | `docs/deck-and-deploy-66` | on 67104ff, not committed | **693 passed** | plain-text deck PDF rebuilt by the new `scripts/deck_text_pdf.py` |
| 12 Dec 2026 | `fix/final-audit-v3` | on 5f9cc80, not committed | **695 passed** | Master Audit v3: off-list suggestions, later orders in "aaj kitne baaki", chips, pill, checkbox (+2 tests) |
| 12 Dec 2026 | `fix/final-audit-v3` | on 9cb6d5b, not committed | **695 passed** | after the demo rehearsal and demo-script fixes (docs only) |
| 12 Dec 2026 | `feat/voice-partial-dispatch` | on 1fdbf4b, not committed | **701 passed** | Action Plan v2 rest: part dispatch by voice (+6 tests), Under the hood, 375px |
| 12 Dec 2026 | `docs/after-69` | 1dee371 | **701 passed** | before the docs PR for the #69 deploy log |
| 12 Dec 2026 | `fix/pin-console-401` | on 4998920, not committed | **702 passed** | open /api/session, no 401 on the PIN screen (+1 test); after the second rehearsal |

## Push log (every push, PR, merge, deploy)

| Date | Branch | Commit | What | Tests before |
|---|---|---|---|---|
| 12 Dec 2026 | `fix/security-dec12` | 90a4986 (PR #63) | merged and deployed to the VPS (before this dump) | 637 |
| 12 Dec 2026 | `fix/qa-pass3-dec12` | c36ba2f | pushed, PR #64 opened (not merged) | 662 |
| 12 Dec 2026 | `fix/qa-pass3-dec12` | c36ba2f | **deployed to the VPS from the branch** (owner asked; not merged). Live check: `app.js?v=42`, `style.css?v=29`, `/orders` → `/#orders`, `/docs` 404, `/api` 401 without PIN, container healthy | 662 |
| 12 Dec 2026 | `fix/qa-pass3-dec12` → `main` | PR #64 merge | CI passed (pytest + compose); merged on the owner's ask; VPS switched back to `main` and rebuilt | 662 (local and CI) |
| 12 Dec 2026 | `fix/qa-pass4-dec12` | 543f93b | pushed, PR #65 opened; CI passed (pytest + compose) | 678 |
| 12 Dec 2026 | `fix/qa-pass4-dec12` → `main` | PR #65 merge | merged on the owner's ask; VPS pulled `main` and rebuilt | 678 (local and CI) |

| 12 Dec 2026 | `fix/finale-checks-dec12` | 90d242b | pushed, PR #66 opened; CI passed (pytest, compose) | 693 |
| 12 Dec 2026 | `main` | c1e0e58 (PR #66) | merged and **deployed to the VPS**. Live check: `/healthz` ok, `app.js?v=47`, `style.css?v=32`, new Busy/Tally buttons and "Aaj ki sheet (Excel)", 208 items, `tally_billed` columns, sample order/question in the container | 693 |
| 12 Dec 2026 | `docs/deck-and-deploy-66` | (this branch) | pushed, one PR for the deck update and the PR 66 deploy notes (owner asked for both together) | 693 |
| 12 Dec 2026 | `docs/deck-and-deploy-66` → `main` | 5f9cc80 (PR #67) | CI passed (pytest, compose); merged on the owner's ask. Docs only (deck, text PDF script), so no VPS rebuild needed | 693 |
| 12 Dec 2026 | `fix/final-audit-v3` | 09c8716 | pushed, PR #68; CI passed (pytest, compose) | 695 |
| 12 Dec 2026 | `main` | 1fdbf4b (PR #68) | merged and **deployed to the VPS** (owner allowed). Live: `/healthz` ok, `app.js?v=48`, `style.css?v=33`, 3 Poochho chips on the page; in the container (208 items) "rooh afza" / "fevicol sh" unknown, "colget" → Colgate, "britania" → the two Britannia items | 695 |
| 12 Dec 2026 | `feat/voice-partial-dispatch` | pushed, PR #69; CI passed (pytest, compose) | | 701 |
| 12 Dec 2026 | `main` | 1807e3b (PR #69) | merged and **deployed to the VPS** (owner allowed). Live: `/healthz` ok, `app.js?v=49`, `style.css?v=34`, "Under the hood" on the page; in the container `dispatch_parts` reads "Order 4 mein se 5 carton Lux auto se gaya" as 5 of the Lux line, "Order 6 gaya" as no part (live data not touched) | 701 |
| 12 Dec 2026 | `docs/after-69` | 1dee371 + this log | pushed, PR opened for the #69 deploy log (owner asked: PR and merge) | 701 |
| 12 Dec 2026 | `main` | 4998920 (PR #70) | CI passed, merged (docs only, no VPS rebuild) | 701 |
| 13 Dec 2026 | `fix/round4-qa-dec13` | (this branch) | full suite before the PR: Round 4 QA fixes + deck Slide 7 | 707 |
| 13 Dec 2026 | `fix/round4-qa-dec13` | 7db6ec9 | pushed, PR #72; CI passed (4 checks) | 707 |
| 13 Dec 2026 | `main` | 31c3d65 (PR #72) | merged and **deployed to the VPS** (owner allowed). Live: `/healthz` ok, `app.js?v=51`, `style.css?v=35`; in the container the stock question answers "outside", Sharma gives 2 party options, top items answers (live data not touched) | 707 |
| 13 Dec 2026 | `docs/after-72` | (this branch) | full suite before the docs PR | 707 |
