# Handoff: Bol-ke-Order

Last updated: 29 Nov 2026 (branch `docs/start-here`, built on `main` 16e76b4 = PR #21). Read this first if you are picking up the project.

## 0. Start here (picking up on another account)

- **State on 29 Nov morning:** `main` is at 16e76b4 (PR #21 merged: UI polish, Hinglish labels, question first, 44 px buttons; before it #20: mic hold / lock, Home tab). Everything from 28 Nov is on `main`, including learning from confirmed orders. 360 tests, CI (pytest + compose) green. No open PRs. Feature freeze: fix only what a real shop test shows.
- **Live link:** https://bol-ke-order.onrender.com (Render free; sleeps when idle, first open took 18 s on 29 Nov; no disk, so orders and imported lists reset on restart). Fine for the demo, not for the shop pilot. **Two problems found on 29 Nov morning:** (1) it ran `app.js?v=19`, older than `main` (v20 after #20, v21 after #21), so Render did not auto-deploy after the merges: check auto-deploy or use Manual Deploy; (2) `BKO_PIN` was on, so the app showed nothing without the PIN. **Fixed 29 Nov ~11:20 am IST:** `BKO_PIN` set to empty on the Render service (the app treats empty as no PIN) and redeployed; `/api/config` now gives 200 without a PIN and the page serves `app.js?v=21`. Judges test the link until 2 Dec. Put the PIN back only on a pilot host with real data, never on this demo link. Scaler: keep the repo and link public and working until 2 Dec.
- **Next, in this order:** (1) shop day: import all items in one file + the party list, practice run, real orders, Pilot CSV (section 8 checklist; for the pilot use a host with a disk at `/data`); (2) video ≤ 3 min (section 9) and idea deck (section 10); (3) submit by **30 Nov 11:59 pm** (section 3).
- **Owner's way of working:** reply in Roman Hinglish (even if they write Devanagari). Push, open a PR or merge only when they ask; the usual flow is branch → commit (with this file updated) → "PR kholo" → "CI pass ho to merge kar do". Before starting, `git checkout main && git pull`: old local branches (`docs-update-*`, `codex-look`, ...) are already merged or stale.
- **Real shop data is not in git, on purpose** (private): the wholesaler's Busy item lists (`List of Items.csv`, pipes and pumps, with prices) and the call recordings (`AUD-20261127-WA0007.m4a`, `...WA0008.m4a`) are in the owner's `Downloads`. Tests use cuts without prices or names (`tests/fixtures/`). Never commit the full files, prices or call text.
- **Local copies and servers:** `E:\scaler\bol-ke-order` (this one; preview config in `E:\scaler\.claude\launch.json`, outside the repo: `bol-ke-order` on port 8000 uses the real `data/orders.db` and `.env`) and `F:\claude code\scalar`, where Docker runs the app with the Sarvam key on http://localhost:8000. Pull `main` in both before testing. Restart a server started without `--reload` after pulling.

> **Rule for every AI agent or person working here (Claude, Codex, anyone):** after any change you commit,
> update this file in the same commit: section 3 (status), 5 (code map), 7 (checked / not checked),
> 8 (limits) and the change log in section 12. The owner switches between AI accounts when one hits its
> limit, so this file is the only memory that carries over. Write in plain English.

## 1. What this is

A voice-first prototype for **Build for Bharat (Scaler × Flow), Round 2**: "build a working voice-first prototype for India". Theme: **Livelihoods and small business**.

Problem (from Round 1): in Indian wholesale shops, phone orders are written on a parchi and typed again into billing software (Busy). It is slow, and wrong items or quantities cause returns and a second dispatch. One wholesaler we interviewed gets about 20 phone orders a day and has agreed to test the prototype.

What it does: staff speak the order in Hinglish, upload the customer's call recording / WhatsApp voice note, or paste a call transcript (from the phone's own call transcript, e.g. Samsung, or any AI app). The app shows what it heard next to what it understood, reads the order back in a local Hindi voice, asks one question at a time about anything unclear, and saves only after "haan, pakka". It then prints a parchi, shares it on WhatsApp and gives a CSV for Busy. Dispatch is also recorded by voice. The shop's own items and parties come from a Busy export or a filled Excel template, and staff teach the app their words from the order screen. A Pilot tab measures time, questions and corrections for the deck.

## 2. Where things are

| What | Where |
|---|---|
| Code | https://github.com/chetankukreja4/bol-ke-order (public, branch `main`) |
| CI | GitHub Actions `tests` workflow: pytest, then `docker compose up --build` with no keys and a check of the main screen |
| Local copy | `E:\scaler\bol-ke-order`; also `F:\claude code\scalar` on the owner's PC, where Docker now runs the app with the Sarvam key (http://localhost:8000) |
| Live URL | **https://bol-ke-order.onrender.com** (Render free plan, deployed 28 Nov, auto-deploys from `main`, test runs only). Set up from https://render.com/deploy?repo=https://github.com/chetankukreja4/bol-ke-order; the owner set `SARVAM_API_KEY` and `BKO_PIN` there (never in the repo). `render.yaml`: plan free, no disk, health check `/healthz`. The free plan sleeps after about 15 minutes idle (first open takes a while) and has no disk, so orders and imported lists reset on every restart or redeploy: fine for the demo link, not for the shop pilot. |
| Code graph | `graphify-out/` (built with graphify 0.9.122 on 28 Nov): `graph.html` to explore, `GRAPH_REPORT.md` for hubs and clusters. Rebuild with `/graphify . --update`; the cache is git-ignored. A copy is in the project files (`graphify/`) |
| Round 1 research | `E:\scaler\Bharat_Ka_Hisaab_Research` |

## 3. Hackathon submission (deadline 30 Nov 2026, 11:59 pm, one submission per team)

The Round 2 brief (Scaler × Wispr Flow message): "build a working prototype for the theme ... A prototype, not a full product", in a repo "with your own Docker Compose file". Submit by 30 Nov, 11:59 pm: **a public repo, a YouTube video walkthrough and an idea deck; a deployed link is optional.** Prizes: ₹30L across 15 winning teams, interviews at Wispr, 500 finale spots.

| Item | Status |
|---|---|
| 1. Public GitHub code with `docker-compose.yml`, starts with no secret keys, 300+ lines of own code | Done. About 5,100 lines of app code (3,400 Python + 1,700 web) + 1,750 lines of tests. Starts with no keys; a missing key shows "key not set". CI checks this on every push. |
| 2. YouTube video walkthrough, 3 minutes or less | **To do.** Plan in section 9. Record it from the real shop test. |
| 3. Idea deck (we plan a PDF: problem, users and how many, what it depends on, launch plan), key points as text | **To do.** Notes in section 10. Use the Pilot tab numbers. |
| 4. Live link (optional bonus) | **Up** for test runs: https://bol-ke-order.onrender.com (Render free, section 2). Also needed for the phone mic (HTTPS). See `DEPLOY.md`. |

Plan agreed on 27 Nov: feature freeze; only fix what the real shop test shows. Day 1 deploy + import the shop's lists + practice run; day 2 real orders in the shop (record the video, download the Pilot CSV); day 3 fixes, deck, video; submit on the 30th well before 11:59 pm.

Progress on day 1 (27 Nov): the wholesaler's real Busy item lists (pipe fittings, pumps) and two real call recordings were run through the app; what they showed is fixed (#9 sizes, #10 review fixes, #11 voice sizes). Still to do: deploy, the party list, the shop day.

Progress on 28 Nov: pre-submission review and fixes (#15), Hinglish check and fixes (#16), noisy two-person calls (#17), learning from confirmed orders (committed, not pushed), Docker with Sarvam checked on the owner's PC, Render free deploy started, local Vosk speech model tried on the owner's PC and not added (section 8).

A friend running `docker compose up --build` on their own machine is still a good last check (the organisers' tip).

## 4. How it works

```
Mic → Sarvam saaras:v4 (if key) or Web Speech hi-IN ──┐
Upload m4a/ogg/mp3 → ffmpeg 25 s chunks → Sarvam STT ──┤
Pasted call transcript → app/transcript.py clean-up ───┤
                                                       ▼
                                     transcript shown on screen
                                                       ▼
                    rule parser (plain code, no LLM)
                                                       ▼
   plain code: Devanagari → Roman, spoken numbers → numbers, fuzzy item
   and party match, dates, one question at a time, corrections, checks
                                                       ▼
   read-back (local Piper voice + screen) → "haan, pakka" → SQLite → parchi + CSV
```

Main rules:
- No LLM. All extraction, matching and number work is normal code (Claude was removed on 27 Nov to keep one paid dependency).
- Never guesses: "sabun" asks the brand; weak matches show top 3; "10 ya 12" / "10 se 12" ask; "Sharma ji" asks which Sharma; two parties in one call ask which; a party with two open orders asks which in dispatch. Uncertain lines are yellow with "Pakka nahi hoon." Only staff link a line to an item.
- "nahi, aath carton" changes only that line; "nahi, parso" only the day; "rehne do" changes nothing. "Pakka nahi", "save mat karo", "sahi hai kya" never save.
- Real calls mix rate talk, conditions and chat. A clause with a quantity is kept even if it says "rate"; a pure rate question is not a line but the item it names is remembered, so "uski bees peti" uses it. "agar ... toh das, nahi toh paanch" becomes one line with two quantities. A generic word with no quantity ("dal rahe ho" is the verb) and a question about something not on the list ("advertisement kitna pada hoga") are talk, not lines.
- The day said last wins ("aaj order, kal bhejna" = kal); a day followed by "nahi" is dropped. "kal parson" together means "some day soon" and is not a day; "abhi" counts only next to a send word ("abhi bhej do"), not in "abhi yahan rakha hai".
- Sizes are part of the item name, never a quantity: `textnorm.glue_sizes` turns "1 inch", `3/4"`, `1 1/2''`, "sawa inchi", "chaar by teen", "40mm", "1 hp", and a pipe class after a size ("3 inch 6 kg", "saadhe das kilo ke") into one token ("1inch", "0.75inch", "1.5inch", "1.25inch", "4x3", "40mm", "1hp", "6kg"), the same way for the Busy names and for what staff say. The matcher scores letters and sizes apart, so "elbow 1 inch" is never Elbow 2"; staff may drop the brand on a list full of brands ("end cap 1 inch" = Astral End Cap 1''; if another brand has the same item, the app asks which); an answer can be the size ("1 inch wala"); a model number ends a name ("mini champ 1"). Questions say the size (`Astral Elbow 1"` or `Astral Elbow 2"`).
- Politeness is not a party ("ji sahab" is not Jain Sahab: the name word itself must be close). A number followed by "rupaye" is a price; fare talk ("kiraya") about nothing on the list is not a line. "bundle" is a unit. In a long call recording or pasted call (40+ words; not a spoken or typed order), a line with no item, only a vehicle, or a whole sentence that matches nothing is talk; short new names ("pachas motor") stay for "Naya item banao".
- Unclear audio → "Awaaz saaf nahi aayi, dobara bolein"; recording kept. 8 s silence → one gentle prompt. Network errors → retry; recording kept. No network at Confirm → the order waits on the phone and is saved later (never dropped; a refused one shows "order atka hai" to fix).
- Prices and discounts are never changed or stored.
- Nothing is saved until confirm; the server checks again before saving (names come from the lists, unit known, date real and near, quantity up to 9999) and saves one draft only once.
- The parchi never prints what the app heard; that text is shown on screen only.

Pages (tabs `#order` (shown as **Home**), `#orders`, `#dispatch`, `#items`, `#pilot`):
- **Home** (the order page): mic with three modes (hold = records only while pressed, stops on release; a quick tap or sliding up while holding = **lock**, records through pauses until tapped again, 5 minute cap; the app's own auto-listen after a question stops after a short pause), upload recording, paste call transcript, type, sample phrases, "Practice order" tick; then Heard text → Check the order → Parchi. Yellow lines have **Kisi item se jodo** (link + learn the heard words), **Naya item banao**; every line has **Hatao**. After saving: print, CSV, WhatsApp, Edit, Cancel, Galat nikla (with Undo).
- **Orders**: All / Aaj jaana / Pending / Dispatched; tap one to see its parchi; "Aaj ki Busy CSV" and a review sheet.
- **Dispatch**: "Dispatch bolo" mic plus a "Waiting to go" list whose mode buttons ask "Pakka?" first. The talk keeps context between turns, so "truck se" and "हां पक्का" continue it. Orders can be named by party or number ("order 6", "order 3, 4 aur 5 ek hi truck"); joined numbers ("345") are split only when exactly one split fits. Cancelled orders say "cancel ho chuka hai".
- **Items**: items and parties; Busy / Excel import with preview; blank Excel templates; add, edit, remove, search. A spoken name used by another item is refused.
- **Pilot**: orders, time to confirm, questions, corrections, % right after saving, stopwatch baseline, CSV; Demo reset only with `BKO_DEMO=1`.

## 5. Code map

| File | What it does |
|---|---|
| `app/main.py` | FastAPI routes: `/api/config`, `/api/login` (PIN), `/api/transcribe`, `/api/parse`, `/api/answer`, `/api/teach`, `/api/learned` (list, `DELETE /{id}`), `/api/line/remove`, `/api/orders` (save, list, `/draft` for edit, `/cancel`, `/wrong`, `/dispatch`, CSVs incl. `?day=today`), `/api/dispatch/parse`, `/api/items` and `/api/parties` (list, add, edit, remove, `/import`, `/template.xlsx`), `/api/pilot` (+ CSV, baseline), `/api/demo/reset`, `/api/speak`, `/healthz`, the static page, and the optional PIN middleware |
| `app/textnorm.py` | Devanagari → Roman, spelling clean-up, spoken numbers (das, dus, ten, pachees, do sau, दस), sizes as one token (`glue_sizes`, `is_size`) |
| `app/catalog.py` | 20 sample items and 7 sample parties (seeds), units (incl. dozen, gram, bundle), dispatch modes, live lists with `replace_items()` / `replace_parties()`, which-party words worked out from the list |
| `app/matcher.py` | RapidFuzz item and party matching (sizes scored apart from letters; names without a brand that 3+ items share; party name word must be close), brand groups, lead checks, picking an option from an answer |
| `app/parser.py` | Rule-based extraction, dates, confirm / correction / leave-it words, two-party detection, talk filters, dispatch parsing (party, mode, order numbers, joined numbers) |
| `app/dialog.py` | Draft order, read-back, next question, answers and corrections (incl. `_edit_by_name`: swap, remove or change a line by its item name), `link_line` (teach), `remove_line`, `draft_from_order` (edit), save checks. When staff pick an item for a yellow line, the line gets `learn` = the heard words |
| `app/learn.py` | `alias_candidates(local_text, cloud_text)`: compares what a local recogniser heard with what Sarvam heard and returns (local words, item) pairs where Sarvam's words name an item; numbers are never learned. Kept for a possible local-speech fallback (section 8); not called by a route yet |
| `app/stt.py` | Sarvam speech-to-text (`saaras:v4`, `translit`, keyterms: parties then most-ordered items), ffmpeg chunking off the main thread, retries |
| `app/tts.py` | Local Piper Hindi voice (`hi_IN-pratham-medium`): Hinglish words → Devanagari (names stay English), sizes said the shop way (`spoken_sizes`: 3/4" → पौना इंच, 2x1'' → 2 बाय 1 इंच, 1.5hp → डेढ़ hp, 6kg → 6 किलो), mp3 via ffmpeg, cache |
| `app/transcript.py` | Cleans a pasted call transcript: removes times, speaker labels, phone numbers |
| `app/importer.py` | Busy / Excel / CSV import for items and parties (header found under title rows; whole-word customer groups; grouped exports; stable codes; spoken names need 3+ letters) and the blank Excel templates |
| `app/pilot.py` | Pilot stats in the draft (start time, source, questions, corrections, test order, offline wait), `summary()`, `csv_rows()` |
| `app/db.py` | SQLite `orders`, `items`, `parties`, `meta`, `learned` (words the app learned: item, words, source `jodo` / `answer` / `stt`, order id; `delete_learned` also removes the spoken name from the item); one order per draft id; edit, cancel, wrong / undo, orders of a day, most-ordered items, demo reset |
| `app/samples.py` | 10 Hinglish test phrases with expected results |
| `scripts/get_voice.py` | Downloads the Piper voice into `models/` (git-ignored); the Dockerfile runs it |
| `static/` | `index.html` (5 tabs), `app.js` (mic engines, voice, pages, teach dialog, offline queue, PIN prompt, imports), `style.css` (Codex look; light + dark). Bump `?v=` on the CSS/JS links when you change them |
| `.github/workflows/tests.yml` | CI: pytest; then `docker compose up --build` with no keys, `/healthz`, main screen, "key not set", one typed order |
| `tests/` | 360 tests (`test_orders`, `test_import`, `test_pilot`, `test_bugfixes`, `test_tts`, `test_improvements`, `test_review_fixes`, `test_teach`, `test_template`, `test_junk_lines`, `test_real_calls` with `tests/fixtures/pipe_items.csv`, `test_review_pr9`, `test_review_round2`, `test_hinglish`, `test_noisy_calls` with `tests/fixtures/noisy_call_ansari.txt`, `test_learning`, a cut of a real pipe/pump list without prices). They never read `.env` (`BKO_NO_DOTENV=1`) |

The server keeps no session state: the browser holds the draft order and sends it back with each answer.

## 6. Run, test, deploy

```bash
docker compose up --build          # http://localhost:8000
pytest -q                          # 360 tests (CI runs them, then the compose check, on every push)
```

Windows local dev (already set up): `.venv\Scripts\python -m uvicorn app.main:app --reload`. Restart a server started without `--reload` after pulling new code: the page loads new JavaScript at once, but old Python keeps running (this caused "still same" on 27 Nov).

Key (optional, never commit it): `SARVAM_API_KEY` in `.env` (not `.env.example`, which is public).

Deploy: see `DEPLOY.md`. Needs a Dockerfile build, port 8000, HTTPS, a volume at `/data`, health check `/healthz`, and `BKO_PIN`.

## 7. What is checked and what is not

Checked:
- **360 tests pass** locally (359 + 1 skipped without the voice model) and in CI (pytest + compose on every PR; #9 to #17 green before merging; the learning commit has not been pushed, so CI has not run on it yet).
- **Hinglish** (28 Nov): 80 real-style orders in Roman, Hindi script and mixed (62 right before the fixes, 80 after) and 22 held-out ones written after the fixes (all right).
- **Noisy two-person call** (owner's 2m48s test call with background noise, through Sarvam on the owner's PC: HTTP 200 in about 9 s, 7 chunks): now 10 Amul Ghee, 12 Lux, 4 bag Atta, 30 Tata Salt, parso, party asked; before it had 500 bag Atta and 8 junk lines. Plus 18 made-up calls; of the 12 written as unseen checks, 7 were right on the first run (the 5 misses were fixed with general rules).
- **Learning** in the browser (scratch DB): after linking "lucks soapy" to Lux Soap and confirming, the Items tab's "Seekhe hue naam" card lists it, and ✕ removes it; no console errors.
- **Docker** (GitHub Actions on every push and PR): `docker compose up --build` with no keys, `/healthz`, the main screen, "key not set", one typed order. Docker is now installed on the owner's PC and `docker compose up --build` runs there with the Sarvam key (page shows "Mic: Sarvam AI", uploads on, a test clip and the Piper voice both worked). Memory use on a 512 MB host is not measured.
- **Sarvam** with the real key: about 0.7 s for a 10 s clip (tested with a Windows text-to-speech sample).
- **Local voice**: a full order spoke 4 lines from `/api/speak` in the browser with no fallback; the owner chose the voice from samples.
- **Browser** (scratch database, phone and desktop, light and dark): every tab, order flow to parchi, edit, cancel, Galat nikla + Undo, WhatsApp link text, Aaj jaana, Busy CSV, offline queue (blocked network, queued, saved once; a passed date shown as "atka hai" and fixed by voice), demo reset, Busy-style imports, Excel template download, teach (Jodo / Naya item, learned for the next order), Hatao.
- **Owner's real calls**: rate talk / "uski" / agar-nahi toh (fixed), and a pump/motor shop call where talk became lines (fixed; verified on the restarted server).
- **A real wholesaler's Busy item lists** (231 pipe fittings, 90 pumps; title rows, Sale Price column ignored) imported with nothing skipped, and **two real call recordings** (5.5 and 3 minutes) through Sarvam upload: no party, day, fare or size guessed; sized lines like "elbow sawa inchi tees" became 30 x Astral Elbow 1 1/4". Checked on a scratch DB. In the browser (27 Nov, after #10): the pipe list order "10 piece astral elbow 1 inch, 5 astral tee 3/4 inch, 8 astral socket" gave Elbow 1" and Tee 3/4" sure, a size question for the socket, "aadha inch wala" picked Socket 1/2", parchi printed the sizes. The voice's mp3 was sent back through Sarvam: it now says "pauna inch", "aadha inch", "do by ek inch", "dedh h p", "sava ek inch", "chhah kilo" (before: "teen slash chaar", "do x ek", no inch).

- **Mic modes** (28 Nov, Playwright Chromium with a fake mic, scratch DB): hold 3 s and drag off the button = still recording until release; tap = locked, still recording after 12 s of silence (past the 8 s prompt), second tap stops; slide up 90 px = locked after release. Opening `#orders` directly now calls `/api/orders` once (was twice). Not yet checked in Edge on the owner's PC or on a phone.
- **UI polish** (28 Nov, Playwright Chromium, scratch DB, 375, 430, 768 and 1440 px, light and dark): on a 375x667 phone the question card and its options are in view above the sticky bar after Samjho; the line the question is about has an amber border; the greyed-out Confirm says "Pehle upar ke sawaal ka jawab do"; empty Orders / Dispatch say "Abhi koi order nahi"; every visible button on the check and done screens is at least 44 px tall; the order flow to parchi still works. Not checked with a real mic or on a real phone.
- **Render free deploy** (28 Nov, desktop browser): `/healthz` gives `{"ok":true}`, the main screen loads, `/api/config` answers 401 "PIN chahiye" until the PIN is entered (`BKO_PIN` is on). The PIN is asked with a browser prompt on the first API call.

Not checked yet:
- **Live link is the latest code and opens without a PIN** (29 Nov morning: it was v19 and behind a PIN; see section 0).
- **The phone microphone over HTTPS on the live link**, and Sarvam / the Hindi voice on Render (needs the PIN; 512 MB memory not measured).
- **The shop's party list from Busy** (items checked; parties tested with Busy-style files we made). Look at the preview before saying yes.
- **A real Samsung call transcript** copied from a phone.
- **WhatsApp link on a real phone.**
- Real shop noise and accents; staff using it for a full day.

## 8. Known limits and next steps

- **Shop-day checklist (pilot):**
  1. Deploy (`DEPLOY.md`): `SARVAM_API_KEY` and `BKO_PIN` as secrets; volume at `/data`; start with a fresh `/data` (old test orders would count in the pilot numbers). Never set `BKO_DEMO` there.
  2. Items tab: "Busy / Excel se items laayein", then parties; check the preview, then "Haan". No Busy? Fill the blank Excel template. **An import replaces the whole list**, so export all items in one file: the wholesaler sent pipes and pumps as two separate "List of Items" files, and importing the second would drop the first. In Busy, export the list with all item groups, or paste both files into one sheet before importing. Add brands that are missing (the calls had "Prakash" and "Aeromax" pipes).
  3. Tick "Practice order" and run 5-10 of the shop's old recordings; on each yellow line use "Kisi item se jodo" / "Naya item banao", and "Hatao" for talk. The app learns the shop's words.
  4. Time 5 normal phone orders with a stopwatch (call end → entry done in Busy). Pilot tab → "Pehle ka time".
  5. Untick "Practice order" for real orders. When a saved order turns out wrong: Orders → open it → "Galat nikla?" (or Edit / Cancel before dispatch).
  6. End of day: Pilot tab → "CSV" for the video and the deck; Orders → "Aaj ki Busy CSV" for billing.
- The browser's speech recognition works best in Chrome/Edge and needs internet. Browsers without it fall back to recording + server STT, which needs the Sarvam key.
- On Android Chrome the live mic does not also keep a recording, so "retry with the same recording" only works for uploads and desktop.
- One shop only; no accounts beyond the optional PIN; no dues or payments (kept out on purpose).
- Spoken quantities: Hindi numbers 1-99 (also in Devanagari), sau / hazaar, and saadhe / sawa / paune / dedh / dhai before them ("saadhe teen sau" = 350, "dedh hazaar" = 1500). "saath" is never 60 (it means "with"). A date can be "3 tarikh" or "3 december"; "may" is not read as a month (it is also "I").
- Hinglish (checked on 28 Nov with 80 + 22 real-style orders, all right after the fix): Roman, Hindi script with English words (the browser writes "ट्वेंटी फाइव पैकेट मैगी टुमारो"; `textnorm._DEVA_ENGLISH` maps such whole words, and the short "a" inside Hindi-script words is dropped: कोलगेट = "colgate"), mixed script, Punjabi "te" / "nu" / "panj". Add a new English word that STT writes in Hindi script to `_DEVA_ENGLISH`. Two number words side by side ("dus bara", "teen chaar") are a range and the app asks.
- Calls (uploads and pasted transcripts with many turns; Sarvam puts each turn on its own line): a number before "ka rate" / "lagega" / "rupaye", after "rate", before "din" / "hafte", in pack talk ("ek peti ke andar baarah hote hain"), or 100+ with no unit is not a quantity. "do do katte" = 2. The shop's echo of the same item and number is one line; the same item later with another number, "X kar dijiye", "nahi, aath kar do" change it; "total baarah" sets the line talked about last (not "total do item", not the whole order's sum, never less); "pink wala do peti" is a note on the item before; "Dettol rehne do" drops it; "Kitne carton? Do carton." fills the line asked about. A unit-less number in price talk always asks. Sarvam speaker labels (diarization) exist only in its Batch API (job, upload, poll), not the sync endpoint the app uses; not used yet.
- **Learning from confirmed orders** (built 28 Nov, no retraining of any model): when staff pick the right item for a yellow line ("Kisi item se jodo", or by answering the question) and then say "haan pakka", the heard words become a spoken name of that item, so the next order understands them. It only learns after confirm, never learns numbers or generic words ("sabun"), and refuses words another item already uses. Everything learned is listed on the Items tab ("Seekhe hue naam") with ✕ to remove it.
- **Local speech (Vosk) tried on 28 Nov and not added.** Vosk small Hindi on the owner's PC: on the noisy call it failed badly ("das peti Amul ghee" came out as garbage, Lux as "लक्ष्मण", and the parser then gave "2014 carton Tata Salt"); on a clean 4.7 s made-up order it was nearly right (only Lux as "लक्ष्य"). It took 81 s for the 168 s call (Sarvam: about 9 s) and peaked at about 450 MB RAM, too much for Render free next to the app. Decision: Sarvam stays the speech engine; Vosk at most later as an offline fallback for short live-mic orders. If that is ever built: local first, Sarvam when confidence is low or lines are unclear and a key is set, and `learn.alias_candidates` turns the difference (local words vs Sarvam's item name) into spoken names learned with source `stt` after confirm.
- **Speaker labels:** Sarvam gives them only in its Batch API (create job, upload, start, poll, download), not the sync endpoint the app uses; not used.
- **Render free plan:** sleeps after about 15 minutes idle, 512 MB, no disk, so data resets on restart. For the real shop pilot use a paid plan with a disk at `/data`, or the owner's PC with Docker.
- Busy integration is CSV only. Bill photo / PDF import was dropped (it would need OCR or an LLM).
- A brand that is not in the item list (the "Prakash" and "Aeromax" pipes in the real calls) stays a yellow line: add it to Busy or with "Naya item banao". A call still gives some yellow lines that are talk ("ek box", "chalis guna"); staff "Hatao" them.
- A Piper voice reads names in English; Hinglish words the app says are mapped to Devanagari by a fixed word list in `app/tts.py` (add new words there). Sizes in names are said the shop way (`spoken_sizes`); a new size notation in a shop's list may need a rule there.
- What staff see under a line ("heard: 5 astral ti 0.75inch") is the cleaned-up text the app matched, not the exact words said; the full words are in the Heard box above.
- Cost: Sarvam speech-to-text per minute is the only per-order cost; the voice is local and free. Measure the cost per order in the pilot; the shop owner said he would pay about ₹2,000 a year.

## 9. Demo video plan (≤ 3 min)

1. 0:00–0:20 Problem: parchi + typing into Busy, wrong orders = returns (shop footage).
2. 0:20–1:20 Phone in the shop, hold **Order bolo** on a real order (sizes show it is real: "10 elbow ek inch, 5 tee pauna inch, 8 socket") → the app reads it back in Hindi → one question ("kaun sa socket?" → "aadha inch wala") → "haan, pakka" → parchi, WhatsApp.
3. 1:20–1:50 Upload a real call recording with chat and bargaining: the talk is ignored; an unknown item is yellow → "Kisi item se jodo" → next order understands it.
4. 1:50–2:15 Dispatch by voice: "Order 3, 4 aur 5 ek hi truck mein gaye" → read-back → "haan pakka".
5. 2:15–2:40 Pilot tab: real numbers from the test day (time to confirm vs the stopwatch baseline, % right after saving).
6. 2:40–3:00 Launch plan: 3 shops, 30 days, the three numbers we measure.

## 10. Pitch deck notes

- Problem and solution: sections 1 and 4. Show the real shop numbers from the Pilot CSV.
- Users: wholesale shop owners and staff (kirana, hardware / PVC, pump and motor shops). Start with 3 pilot shops (one has agreed). Do not claim a national count we have not verified.
- What it depends on: Sarvam speech-to-text (the only paid service, per minute); the browser's free recogniser as a fallback; Piper Hindi voice (local, free); ffmpeg; SQLite. No LLM. If Sarvam stops working or gets too costly, the live mic switches to the browser's recogniser and typing / pasting always works; only recording uploads stop until another STT provider is plugged into `app/stt.py`.
- Onboarding: Busy export or a filled Excel template; the app learns the shop's own words from the order screen.
- Launch plan: pilot in 3 shops for 30 days, measure (1) time from end of call to confirmed order, target under 1 minute; (2) returned or re-dispatched orders, target half; (3) 95% of orders right after saving, and staff using it for 15 of 20 daily orders. Then other shops in the same market through the first wholesaler's network.

## 11. Accounts

- GitHub: `chetankukreja4` (repo owner).
- Hosting: Render free plan, being set up by the owner (section 2 and `DEPLOY.md`). Keys go only in the host's secret settings.

## 12. Change log (newest first)

| Commit | What changed |
|---|---|
| start here (branch `docs/start-here`) | New section 0 "Start here" for the next account: state on 29 Nov (main 16e76b4 after #21), live link, next steps, way of working, private data, local copies. Brings back the section from the unpushed local branch `docs-update-4`, updated. Also: PR #21 checked before merging (359 pass + 1 skip; phone 375 px light and dark: question first, brand question, parchi, "Aur", Dispatch empty and pending lists, no console errors; mic not tested) and the live link's two problems. Docs only |
| UI polish (#21, merged as 16e76b4, branch `claude/project-thread-6gx7w2`) | From a UI review: on Check the order the question, mic and typed answer now come before the item lines, the asked line is outlined, and the sticky bar says why Confirm is greyed out; toasts sit above the sticky bar; `--muted` darkened to #5f6c67 (4.8:1 or more on every light surface); `.btn-xs`, `.btn-sm`, summaries, tabs, theme button at least 44 px; phone header shows status pills only when something is off; smaller phone titles; consent note and Practice tick moved below the mic; dates as "kal, 30 Nov" on screen and in lists (`shortDate` / `longDate`), WhatsApp text uses the long date; empty Orders / Dispatch messages fixed; headings and buttons in Hinglish; done screen has one main button (+ Naya order), WhatsApp / Print side by side, Edit / Cancel / Galat nikla under "Aur". `?v=21` |
| mic lock (branch `claude/project-thread-nidvfd`) | Owner's Edge test: "Order bolo" stopped mid-order. Cause: a press under 400 ms became tap mode, which stopped after 1.6 s of quiet, so a pause cut the order. Now `bindMic` has hold (stops only on release; pointer capture so drifting off the button does not stop it; a system pointercancel switches to lock instead of cutting), lock (tap or slide up 60 px; records until tapped again; 5 min cap; amber ring and hint text) and auto (only the app's own `listen()` after a question). Home tab renamed from "Order" (hash still `#order`). Opening Orders/Dispatch directly loaded the list twice (`flushQueue` and `route` both called `loadOrders`); `flushQueue` now reloads only if it saved a queued order. `?v=20` |
| Live link (branch `claude/project-thread-vaept2`) | Render free deploy at https://bol-ke-order.onrender.com for test runs; docs only |
| Live link (branch `claude/project-thread-vaept2`) | Deployed on Render free at https://bol-ke-order.onrender.com for test runs; docs only, no code change |
| learning (branch `claude/project-thread-lnqsy9`, committed, not pushed) | Learning from confirmed orders: a yellow line that staff link to an item (by Jodo or by answering) teaches the heard words when the order is confirmed; new `learned` table, `GET /api/learned`, `DELETE /api/learned/{id}` (also removes the spoken name), Items tab card "Seekhe hue naam" with ✕; `app/learn.py` (`alias_candidates`) for the local-speech plan. Also: HANDOFF brought up to date with all of 28 Nov (PRs #14-#17, Docker + Sarvam on the owner's PC, Render free deploy, Vosk tried and not added). 360 tests (`tests/test_learning.py`) |
| noisy calls (#17, merged) | From the owner's noisy 2-person test call (2m48s, Sarvam translit; `tests/fixtures/noisy_call_ansari.txt`): it gave 500 bag Atta from "paanch sau ka rate", Lux 6 instead of 12, and 8 junk lines (pack size "ek peti ke andar baarah", echoes "12 can", "do peti", totals "6 total" / "12 gaye", price 490, "4 ya 5 din"). Now: 10 Amul Ghee, 12 Lux, 4 bag Atta, 30 Tata Salt, parso, party asked. Rules in `parser.extract_rules` (call mode): `_not_an_order_number` (price, delivery time, pack size, "das kilo wale", unit-less 100+), number said twice once, `_echo_of`, `_update_named`, totals via `_last_said`, "kar dijiye" changes, `_VARIANT_WORDS` notes, `_dropped_item`, `_fills_unnamed`; a call is also "long" with 6+ turns. 18 made-up calls in `tests/test_noisy_calls.py`: 6 used while writing, 12 written after as unseen checks (7 right on first run; the 5 misses fixed with general rules). 349 tests |
| Hinglish (#16, merged) | From the 28 Nov Hinglish check (80 real-style orders: 62 right before, 80 after; 22 more held-out ones all right). Saved wrong before: "day after tomorrow" was kal; "Lux nahi Dettol" kept Lux; "teen chaar carton" was 4. Answers: "Lux de do" picked the second brand with 2 carton ("do" is the verb; plain numbers pick an option only as a short answer, and a quantity in an answer needs a unit or digits: `parser.stated_quantities`); "second one" set 1 carton; "Surf 8 kar do", "Lux 12 karo", "sorry, 12 carton Lux" now change that line instead of adding one; "Surf hata do" / "nahi chahiye" remove it; "Lux ki jagah Dettol" / "Dettol instead of Lux" swap it (`dialog._edit_by_name`). In the order: "sorry 12", "nahi nahi 12", "no wait, 12" change the line before; "kal, nahi nahi 12" keeps kal; "dus bara", "paanch-chhe" are ranges (ask); "twenty paanch" = 25; "half dozen"; "5th ko" is a date; Punjabi "te" (and) and "panj". Hindi script: English words as STT writes them (ट्वेंटी, टुमारो, ट्रेडर्स, स्टोर्स, ऑयल, टी...) and the short "a" inside words (कोलगेट, सरसों). 330 tests (`tests/test_hinglish.py`) |
| review round 2 (#15, merged) | From the 28 Nov pre-submission review. Quantities were saved wrong with no question: "saadhe teen sau" was 300, "sava sau" 100, "paune do sau" 200, "डेढ़ सौ" 100, "dedh hazaar packet" 1.5 carton, "saadhe paanch" 5; now 350, 125, 175, 150, 1500 packet, 5.5 (`textnorm.parse_number_at`: `QTY_HALF`, hazaar). Hindi-script units पैकेट / लीटर / पीस were not units (so "3 लीटर तेल" saved as 3 carton). परसों was not a day. Number words 31-99 added (and their Devanagari spellings like "pachapan"). "3 tarikh" / "15 तारीख" / "3 december" are the delivery date (`parser.date_spans`), not a line. "10 nahi 12" inside the order changes that quantity instead of adding junk lines. A yellow line with nothing to suggest asks "10 carton kya? Item ka naam bolein." instead of "'ye item' matlab ?". The Docker build no longer fails if the Hindi voice cannot be downloaded (the browser voice is used); the download has a 60 s timeout. Removed unused `db.latest_open_order`, `parser.find_order_number`, `pilot.now_iso`. 280 tests |
| code graph (#14, branch `claude/project-thread-0fvxwz`) | Added `graphify-out/` (graph of all code and docs: 818 nodes, 43 clusters, no import cycles; hubs `build_draft`, `norm`, `answer`). Cache and local paths git-ignored. No app code changed |
| docs (branch `docs-update-3`) | Section 3 now quotes the Round 2 brief (public repo, YouTube walkthrough, idea deck; deployed link optional); CI note covers #12 and its `main` run; section 11 no longer says Dostack (host not chosen) |
| 95b9aab (#12, branch `docs-update-2`) | HANDOFF, README and DEPLOY brought up to date with `main` 7dab070 after #9-#11: day-1 progress, line counts, CI state, "an import replaces the whole list" (export all items in one file), missing brands, the "heard" line, the size question in the demo plan |
| voice sizes (branch `fix/voice-sizes`) | Found in the browser check: the voice read `3/4"` as "teen slash chaar", `2x1''` as "do x ek", `1.5hp` as "ek dashamlav paanch", and dropped "inch". `tts.spoken_sizes` now says sizes the shop way (पौना / आधा / डेढ़ / सवा / ढाई / साढ़े, बाय, इंच, किलो, डिग्री for 45*); the quotes round heard words in "Pakka nahi hoon. '...' matlab" are not inch marks. Checked by sending the voice's mp3 back through Sarvam. 239 tests |
| review fixes (branch `fix/review-pr9`) | From the code review of PR #9: a brand-less name now goes to every item on a branded list, so Astral and Prince Elbow 1" tie and the app asks; "1 inch wala" answers a size question; the long-call talk filter runs only on uploads and pasted calls, so a long spoken order keeps "20 bori" and asks; a quoted number (`lux "10" carton`) is not inches; talk words that are in an item name stay ("Pass Pass", "Bat"); money words drop a line only if it names nothing on the list; "das kilo wala" stays 10 kg (a class only when a quantity follows); "90m" stays metres ("mm" marked before de-doubling); "rs 250" is a price; "bhej do abhi" is today. 227 tests |
| real calls, pipes (branch `fix/real-call-pipes`) | From a real wholesaler's Busy lists and two call recordings: sizes are part of the name, never a quantity ("10 elbow 1 inch" was 2 lines, "3/4" was 3 and 4); size-aware matching, brand may be dropped, model numbers ("mini champ 1"); questions say the size; "ji sahab" no longer picks Jain Sahab; "rupaye" after a number and fare talk are not lines; "bundle" unit; "kal parson" and "abhi" in talk are not a delivery day; long calls drop item-less and sentence lines; an item said as "nahi hain" is not a line. Also fixed: clauses never split at "aur" (a backspace character was in the regex). 207 tests |
| docs (branch `docs-update`) | README rewritten for main; HANDOFF sections 1-10 brought up to date (pages, rules, code map, checks, shop-day checklist, demo and deck notes); DEPLOY host notes and checks updated |
| junk lines (branch `junk-lines`) | From a real pump/motor shop call: a generic word with no quantity ("dal rahe ho" is the verb daalna) and a question about something not on the list ("advertisement kitna pada hoga") no longer become order lines; "bhejun" is filler. Every line has "✕ Hatao" to drop a line the app got wrong (`POST /api/line/remove`, counted as a correction). Real unknown items ("pachas motor", "barah submersible") still become yellow lines |
| Excel template (branch `excel-template`) | Shops without Busy fill a plain Excel sheet: `GET /api/items/template.xlsx` and `/api/parties/template.xlsx` (header row only, plus a "Kaise bharein" help sheet; no example rows that could be imported by mistake). Import buttons now say "Busy / Excel se ...". The importer reads the sheet that has a Name header even if the help sheet was open when saved, and parties accept a "Spoken names" column. Bill photo / PDF import was considered and dropped: it would need OCR or an LLM |
| teach items (branch `teach-items`) | A yellow line ("Pakka nahi hoon") now has "Kisi item se jodo" (pick an item; the heard words become its spoken name, unless another item already uses them or it is a generic word like "sabun") and "Naya item banao" (add-item form filled with the heard words; saving links the line). `POST /api/teach`. Only staff link; the app never does. For shops with their own catalog (PVC fittings, pipes, tanks): import Busy first, then teach the words from 5-10 practice recordings. Checked in the browser on a scratch DB |
| CI compose (branch `ci-compose`) | The Docker CI job now does what the organisers do: `docker compose up --build` with no keys, then `/healthz`, the main screen (`/`, app.js, style.css), "key not set" in `/api/config`, and one typed order through `/api/parse` |
| Docker checked (branch `improvements`) | HANDOFF: the Docker build passes in CI; the CI row moved from section 2 to this change log |
| CI (all branches) | `.github/workflows/tests.yml`: every push and PR runs `pytest` and builds the Docker image, starts it with no keys and checks `/healthz` |
| review fixes 2 (branch `improvements`) | From the code review of the whole branch: an order that waited offline is never dropped (a refused one shows "order atka hai" and opens to fix), and the wait is not counted as order time (`offline_seconds`); Busy sub-groups like "Wholesale Parties" stay customers (whole-word group check); grouped exports read sub-group heading rows; PIN login allows 5 wrong tries per 10 minutes per address and never 500s on odd characters; late pending orders can be edited, and a new order with a past date says "pichhli hai"; the day can be changed by voice ("nahi, parso", or just "kal" when the date has passed); cancelled orders say "cancel ho chuka hai" in dispatch; item and party names keep their English reading in the voice. 145 tests; offline flow checked in the browser |
| improvements (branch `improvements`) | Edit a saved order (it comes back to Check the order; voice or taps change it; same number, `edited_at`) and Cancel it (status `cancelled`, left out of pending, dispatch and pilot numbers); "Aaj jaana" filter (pending, due today or late); "Aaj ki Busy CSV" (`/api/orders.csv?day=today`, every order of the day, no limit); parchi on WhatsApp (wa.me link, the shop picks the contact); an order confirmed with no network waits on the phone and is saved when it is back (draft id stops duplicates); Sarvam keyterms put the most-ordered items first; Demo reset on the Pilot tab, only with `BKO_DEMO=1` and RESET typed. Already done earlier: shop PIN, open-order count in dispatch, Practice order layout. Checked in the browser on a scratch DB. Not pushed |
| local voice (branch `codex-look`) | The app speaks with a local Piper Hindi voice (hi_IN pratham, chosen by the owner): `app/tts.py`, `POST /api/speak`, Hinglish words turned into Devanagari, names stay English. Free, no key; ~0.1 s per line after the first. `python scripts/get_voice.py` downloads the model (64 MB, git-ignored in `models/`); the Dockerfile does it at build. Without it the browser voice is used. Checked in the browser: a full order (read-back, brand answer, confirm, saved) spoke 4 lines from `/api/speak`, all played, no fallback, no console errors. How it sounds was judged by the owner from samples. Not pushed |
| bug fixes (branch `codex-look`) | From the 27 Nov full check: "pakka nahi" / "save mat karo" / "sahi hai kya" never save; one draft saves one order (double tap, network retry); "rehne do" changes nothing; dozen and gram are units; the day said last wins and "kal nahi" is dropped; two parties in one call ask; a party with two open orders asks which in dispatch; "Waiting to go" taps ask "Pakka?"; the Orders list keeps every pending order; an item said without a quantity asks "kitna?"; save takes names from the lists and checks unit, date (up to 60 days) and quantity (max 9999); "10 se 12" asks which; re-dispatch refused, mode checked; "Galat nikla" has Undo; a spoken name used by another item is refused; grouped Busy exports skip headings and bank rows; ffmpeg no longer blocks the server; optional `BKO_PIN`. Checked in the browser on a scratch DB. Not pushed |
| Codex layout (branch `codex-look`) | Pages rebuilt in the Codex structure: heading row (title left, action right), content in white cards, equal two-column cards (Order: voice / paste; Dispatch: voice / waiting list; Done: parchi / next steps; Pilot: details / baseline), 3x2 pilot tiles, text-only page nav, footer. Paste box shows first; "Type the order instead" swaps it (same JS). Order lines show the name left and quantity right. Not pushed |
| Codex look (branch `codex-look`) | New look from the Codex prototype: `style.css` rewritten, Order page split into two cards (Voice or recording / Paste or type), "b." brand mark, page nav at the top on phones too. Only CSS and HTML wrappers changed; `app.js`, the backend and every element ID are the same. Checked in the browser: all tabs, the order flow, desktop and phone, light and dark |
| review fixes (branch `pilot-ready`) | After a whole-branch review: exact full item names are accepted even with a generic word ("toor dal", "haldi powder"), a "which brand?" never has zero options and shows at most 8; Busy group only from an exact name; numeric/short aliases dropped and numbers never name a party; near-same party names ("Shiv"/"Shiva") ask; party and item codes stay the same on re-import; Sarvam keyterms keep 20 parties first; odd CSV bytes read; the pilot clock starts when staff start the order (browser sends `elapsed`), and the Pilot tab says what is timed |
| deploy notes (branch `pilot-ready`) | Shop-day checklist (section 8); DEPLOY.md: import Busy lists after the first deploy |
| import buttons (branch `pilot-ready`) | Items tab: "Busy se items laayein" / "Busy se parties laayein" (preview, then "Haan" replaces the list) and a read-only Parties list. Checked in the browser on a scratch DB: CSV with a title row, 3 items + 2 debtor parties loaded, "Verma ko ..." asks which Verma, new item matched |
| party import (branch `pilot-ready`) | Parties in SQLite (`parties` table); `GET /api/parties`, `POST /api/parties/import` (only Sundry Debtors when the file has groups). "Which Sharma?" words are worked out from the list (`catalog.ambiguous_words`), so imported parties ask too |
| item import (branch `pilot-ready`) | `POST /api/items/import` (preview; `?commit=1` replaces the item list). Needs `openpyxl` (added to requirements) |
| pilot tab (branch `pilot-ready`) | Pilot tab (numbers, baseline stopwatch times, CSV); "Galat nikla" on a saved parchi; "Practice order" tick on the Order page; the app sends mic/upload/transcript/typed. Checked in the browser on a scratch DB: 3 orders, one marked wrong, phone size, dark theme |
| pilot numbers saved (branch `pilot-ready`) | Orders save `stats` + `seconds_to_confirm` (old DBs get the new columns automatically); `POST /api/orders/{id}/wrong` (Galat nikla); `GET /api/pilot`, `/api/pilot.csv`, `PUT /api/pilot/baseline` |
| pilot stats (branch `pilot-ready`) | Each draft carries `stats`: start time, source, questions answered, corrections; `/api/parse` takes `source` and `test` |
| plan (branch `pilot-ready`) | Implementation plan `docs/superpowers/plans/2026-11-27-pilot-ready.md` (7 tasks; 1-3 first) |
| design doc (branch `pilot-ready`) | Design for shop-ready + pilot numbers; no code change yet |
| parser fix (after `948189e`) | Parser: keep order clauses that mention rate, "uski/usmein" point to the last item, "agar ... nahi toh" gives two quantities to ask; condition shown on the line |
| `d5bc63c` | Dispatch keeps context between turns; Hindi "हां पक्का" works; find orders by number; several orders in one truck; split joined numbers like 345 |
| `e33375e` | Parchi no longer prints the heard text; nicer dates |
| `69e458d` | Four tabs (Order, Orders, Dispatch, Items); Items page backed by SQLite; Paste call transcript; Hindi title removed |
| `afcf5db` | Live mic uses Sarvam `saaras:v4` (translit + keyterms) when the key is set; LLM (Claude) removed, Sarvam is the only paid service |
| `24eeee3` | Handoff and deploy docs; container ready for the cloud |
| `0160eb6` | Dark theme |
| `1c7a054` | First version |
