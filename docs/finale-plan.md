# Bol-ke-Order: finale plan (13 Dec 2026)

Scaler ki finale mail ("WELCOME TO THE FINALE!", 12 Dec) aur uske baad ki baat-cheet ka final nichod. Isme do hisse hain:
**jo hum pakka karenge**, aur **jo time mila to kar sakte hain**. Demo ke bole jaane wale shabd `docs/demo-script.md` mein hain.

## 1. Mail mein kya hai

- **Check-in:** subah 7:30–7:45, Gate 6 ka Registration Area. Gaadi se aayein to Gate 7. Team check-in code mail mein hai.
- **Saath laana:** event ticket (RSVP mail), laptop + charger, sarkari photo ID (digital chalega). Mic wale headphones bhi laane ko kaha hai.
- **Din ka kram:** opening keynote → **5 ghante ka build sprint** (mentors ka feedback daalna) → Round 1 (sab teams, mentors) → Round 2 (top 15, jury) → awards → 8:00 PM khatam.
- **Prize:** ₹30L, 15 teams mein. Pehla ₹7L, doosra ₹5L, teesra ₹3L, 4–10 ko ₹1.5L, 11–15 ko ₹90,000. Top team ko Singapore trip.
- **3 special awards** (top 15 ke alawa): Best UX, Moonshot, **Best Use of Voice**. Top 3 aur special award jeetne walon ko interview ka mauka.
- **Jury (Round 2):** Vaishak Prashanth (Nexus Ventures), Dhruv Jain (PeakXV), Gajendra Jangid (Cars24), Kaushik Srinivasan (Together Fund), Suhas Motwani (The Product Folks), Kiran Bangalore (Microsoft), Amar Srivastava (Scaler). Zyaadatar investor aur founder hain.
- Emergent ke 200 credits milenge (optional). Hamein inki zaroorat nahi.

## 2. Number kaise milenge, aur hum kahan hain

### Round 1: mentors, sab teams, 100 marks

| Criteria | Weight | Hamare paas | Dikhana kaise hai |
|---|---|---|---|
| **Build depth**: APIs ke aage ka logic, data, fallbacks | **50%** | Apna rule parser (koi LLM nahi), "andaaza nahi, sawaal" niyam, item ke unit ka check, Busy aur Tally bill files, partial dispatch aur Undo, offline queue, Sarvam → phone ka recogniser → typing fallback, 707 tests | 60 second ka "under the hood": galat suna to sawaal, "nahi, aath carton" correction, Busy file import. Mentor puchhe to tests aur fallback dikhao |
| **Live reliability**: mentors khud, bina script ke | 20% | 4 QA rounds ke saare bug theek, echo guard | Sabse bada khatra: catalog chhota hai. Mentor ko practice order ka tick lagakar do, aur bina PIN wala laptop demo do |
| **Voice-first flow** | 15% | Order, sawaal, correction, pakka, dispatch, repeat: sab awaaz se | Mentor ko mic pakdao, typing nahi |
| **User fit for voice** | 15% | Wholesaler phone par order leta hai, haath bhare hote hain, Hinglish bolta hai, staff ko typing nahi aati | Dukaan ki ek asli kahani, aur pilot ke numbers agar mile |

### Round 2: jury, top 15, 100 marks (har ek 25%)

- **Problem aur market:** kaun (Busy/Tally chalane wala wholesaler), dard kya hai (call ke baad parchi, galat maal, dobara bhejna). Market ka sirf wahi number bolein jiska source ho.
- **Competition aur moat:** typing apps aur ERP data entry se tulna. Moat: dukaan ke seekhe hue shabd, Busy/Tally mein seedha bill, aur bharosa (app kabhi andaaza nahi lagata, read-back aur "haan pakka" ke bina save nahi).
- **Technical depth:** Round 1 wali cheezein, pitch ki bhasha mein.
- **Risks aur jawab:**
  - STT galat sune → sawaal poochhta hai, read-back, peeli line.
  - Sarvam ka kharcha ya band ho jaana → phone ka recogniser aur typing.
  - Privacy → koi rate ya daam store nahi hota, PIN, data dukaan ka.
  - Staff ki aadat → pehle din se practice order, aur Busy wahi rehta hai.
  - Galat dispatch → ab Undo hai.

## 3. Jo hum pakka karenge

### Aaj raat (12 Dec)
0. **Code (ho gaya, section 7):** popup wala auto-mic bug, anjaan item par random naam, bada kirana catalog (208 items), awaaz se sawaal-jawab, "bol rahi hai / ab boliye" patti, mic level bar, reload ke baad order wapas. Branch par hai; PR/deploy owner ke kehne par.
0. **Demo companies mein naye items:** Tally (BKO Demo Traders) mein 12 Dec raat ko import ho gaye: 208 stock items (Import → Masters, "Ignore Duplicates"). Busy (BKO Demo Traders, COMP0002) mein bhi ho gaye: `bko-demo-masters-kirana.DAT` → Data Export/Import (XML) → Import Data; purane masters nahi badle; Item list "1 / 208". Ab demo mein naye items ke bill bhi Busy/Tally mein jaayenge. (Busy 21 us raat pehle khud band ho rahi thi; owner ke kholne par chali. Demo se pehle ek baar khol ke dekh lena.)
   - **Naye items ka bill Busy mein import karke dekha (12 Dec):** "Gupta Kirana ko 2 carton Red Label, 3 carton Lays aur 1 carton Hide and Seek" → Busy bill 1/2026-27 (01-04-2026), teeno item aur maatra sahi. Screenshot: `Downloads\bko-demo\busy-kirana-bill-imported.jpg`.
   - **Dhyaan:** Busy import ke "Voucher Details to be Updated" mein **"Add New Voucher" par tick** lagao. Bina tick ke Busy "imported Successfully" bolti hai, par bill nahi judta.
   - Test bill check ke baad delete kar diya (Sales → Modify → Delete F8). Busy demo company mein phir koi voucher nahi.
   - **Tally mein bhi wahi order import karke dekha (12 Dec):** Import → Transactions → `bko-tally-kirana-test-bill.xml` → Day Book: 1-Apr-26, Gupta Kirana, Sales Vch 5, Red Label 2 Ctn × 1,800, Lay's 3 Ctn × 1,475, Hide & Seek 1 Ctn × 1,075 = ₹9,100, narration "Bol-ke-Order #1". Screenshot: `Downloads\bko-demo\tally-kirana-bill-imported.jpg`. Test bill check ke baad delete kar diya (Day Book → Alt+D); Tally demo company mein phir 0 voucher.
   - **Poora flow app ke UI se (12 Dec):** `demo.py` wala app → "Order type karo": "Sharma Traders ko 5 carton Amul Butter, 2 carton Clinic Plus aur 3 carton Head and Shoulders aaj" → Haan pakka (Parchi #6) → Orders → "Aaj ke Busy bills" (1 bill, date 01-04-2026) → file → Busy import: bill 1/2026-27, Sharma Traders, Local-18%, teeno items/maatra sahi (rate staff bharta hai). Tally: "Aaj ke Tally bills" → import → Sales No. 6, ₹24,575 (725/4,175/4,200 demo rate), narration "Bol-ke-Order #6". Screenshots: `Downloads\bko-demo\busy-e2e-bill.jpg`, `tally-e2e-bill.jpg`. Dono test bill baad mein delete kiye: Busy aur Tally demo companies mein 0 voucher.
   - **Owner ke kehne par badla (12 Dec):** do button, har ek apne software ke format mein: "⬇ Aaj ke Busy bills" (Busy XML .DAT) aur "⬇ Aaj ke Tally bills" (Tally XML). Dono ka format alag hai, isliye ek button nahi. Busy aur Tally ka "file mein gaya" hisaab ab alag: Busy file lene ke baad bhi Tally box mein wahi order aata hai (pehle 0 dikhata tha). Har software apna bill do baar nahi banne deta.
   - "Aaj ki Busy CSV" ka naam ab **"⬇ Aaj ki sheet (Excel)"**, aur order save screen par "⬇ Excel sheet": ye sirf dekhne/Excel ke liye, isse bill nahi banta.
   - Mic browser pane mein band hai, isliye order type karke diya; bolne wala hissa asli phone par check karna.
1. **Sarvam ka balance check karna.** Credits khatam hue to ritu ki awaaz aur server STT dono band. Reliability ke liye sabse zaroori. (Aapke live test mein 12 Dec ko credits chal rahe the; kal subah phir dekh lena.)
2. **Asli phone par echo test:** speaker par order, app apni awaaz se "Haan pakka" save na kare. Lock 🔒 button aur dispatch Undo bhi ek baar.
3. **`demo.cmd` se poori rehearsal**, `docs/demo-script.md` shuru se ant tak, Busy aur Tally import ke saath.
4. **Backup screen recording** (laptop aur pendrive dono par).
5. **Deck update (ho gaya, 12 Dec raat):** live link https://deltaxtool.online, Busy/Tally slide (screenshots ke saath), upar ke charon Round 2 points, Moonshot slide, tests 693. `docs/deck/Bol-ke-Order_Idea_Deck.pdf`, 13 slides. "2.5 Cr MSME" jaisa koi number tabhi, jab uska source ho.
6. Charger, ID, ticket, phone hotspot, headphones.

### Finale ke din
1. 7:30 tak Gate 6.
2. **Build sprint (5 ghante).** Bada catalog aur sawaal-jawab aaj raat hi ban gaye, isliye sprint halka hai:
   1. **Mentors ka feedback: 90 minute khaali rakho.** Unka chhota suggestion turant live dikhana sabse zyada number dilata hai.
   2. ~~Awaaz se thoda maal bhejna~~: 12 Dec raat ban gaya ("Order 5 mein se 2 carton Maggi tempo se gaya").
   3. Optional: pehli baar kholne par 3 step ki chhoti patti.
3. **Eval se 1 ghanta pehle code freeze.** Sirf poore test suite se pass build hi VPS par jaaye.
4. Har deploy ke baad page source mein naya `app.js?v=` check karna.

### Special awards
- **Best Use of Voice (pehla target):** demo ke pehle 60 second mein voice ke 3 wow moments: (1) Hinglish order aur "dedh", "das das" jaise number words, (2) "nahi, aath carton" se sirf wahi badalna, (3) app ka sawaal "Kaun sa tel brand?". Uske baad awaaz se dispatch aur "pichhla wala hi bhej do".
- **Best UX (doosra target):** bada mic (hold ya lock), live text, peeli line = pakka nahi, chips, sirf badlaav bolna, dark mode, 375px phone, saari bhasha Hinglish. Sprint mein polish ho sakti hai (neeche dekho).
- **Moonshot:** build nahi. Deck mein ek slide: "Busy/Tally chalane wali har wholesale dukaan ke liye voice order layer", aur roadmap.

## 4. Jo time mila to kar sakte hain (optional)

- **UX polish:** pehli baar kholne par 3 step ka chhota guide ("bolo → check karo → haan pakka"); save par saaf "✔" pal; har error ke saath agla kadam.
- **Thoda maal awaaz se bhejna:** ban gaya (12 Dec raat): "Order 5 mein se 2 carton Maggi tempo se gaya", "ABC ka 2 peti Lux rickshaw se".
- **Mentor mode:** laptop par `demo.cmd`, bina PIN, practice data. Ya phone par pehle se login.
- **Ek-page Pilot report** (Pilot tab → 🖨): tabhi, jab asli shop-day ke numbers hon.

## 5. Kya nahi karenge (finale tak)

- Bade ya risky changes: naya STT provider, LLM, WhatsApp intake, photo se order.
- Rates, discount, credit, dues: jaan-boojh kar bahar hain.
- Bina source wale market numbers.
- PIN badalna: ye finale ke **baad** (QA reports mein PIN likha tha).

## 6. 12 Dec raat ke checks (sab pass)

- **Partial dispatch, poora flow, browser mein khud chala kar:**
  - thoda bhejna, aur galat maatra par rok;
  - doosra part bhejna, aur uska Undo (sirf wahi part wapas);
  - likh kar dispatch se baaki maal;
  - "Baaki maal nahi jaayega" se order band;
  - parchi, WhatsApp text aur loading report.

  Isi check mein ek bug mila aur theek kiya: dispatch ka "Pakka?" box, mic band hone ya chup rehne par khaali ho jaata tha.
- **Busy aur Tally bill export:** 11 Dec ke checked version aur aaj ke code par same orders banaye. Busy XML, Tally XML, preview aur loading report **byte-for-byte same** nikle. Busy CSV mein sirf Excel wala BOM naya hai, jo jaan-boojh kar joda gaya.
  - Partial maal sahi bill hota hai.
  - Practice aur cancelled orders bill mein nahi jaate.
  - 11 Dec ki files Busy aur Tally demo companies mein import ho chuki thi. Isliye demo companies mein dobara voucher nahi daale; wo saaf hi rahengi.
- **Busy, Tally aur Excel imports:** demo masters (Busy .DAT, Tally XML), Tally full Master.xml, pipe CSV, aur bhara hua Excel template. Sab ke nateeje purane version jaise hi hain. Import ke baad Busy bill bana, aur Tally-only dukaan ka bill bhi bana.
  - Ek purana bug mila aur theek kiya: Excel se joda item "gold wala lux" kehne par bina poochhe Lux Soap ban jaata tha. Ab Lux Gold banta hai.
- Poora test suite: **679 passed**.

## 7. 12 Dec raat: owner ki PDF ke baad jo bana

Owner ki "Finale Evaluation & Strategy" PDF (live site par khud test karke) aur is plan ko milaya. Do asli bug aur PDF ke Phase 1 / Phase 2 ke kaam aaj raat hi kar diye. Pipe/hardware wala showcase nahi rakha; sirf kirana.

- **Popup khula ho to app mic nahi kholti.** Pehle "Kisi item se jodo" ya "Naya item banao" ke peeche auto-mic chalu rehta tha, aur "Haan" sun kar galat item jud gaya (live test). Ab popup khulte hi awaaz aur mic band ho jaate hain.
- **Bilkul anjaan item par random naam nahi.** Pehle "Haldiram Bhujia" par app "matlab Aashirvaad Atta, Tata Tea, Toor Dal?" poochhta tha. Ab bolta hai: "'xylo' list mein nahi mila. Naam dobara bolein, ya 'Naya item banao' / 'Kisi item se jodo' dabayein." Milta-julta naam ("lifbo" → Lifebuoy) ho to sujhaav pehle jaise aata hai.
- **Bada kirana catalog: 208 items** (pehle 20). Doodh, dahi, makkhan, paneer, jam, ketchup, biscuit, chocolate, namkeen, chips, cold drink, chai, coffee, atta, maida, besan, sooji, chawal, dal, masale, tel, ghee, noodles, sabun, detergent, shampoo, paste, safai, pooja ka saaman. Sirf naam, unit aur bole jaane wale naam; daam nahi. Aam jaankari se likha hai, kisi site se copy nahi.
  - Jahan ek shabd ke kai brand hain ("doodh", "chai", "biscuit", "cold drink", "shampoo", "ghee", "atta", "chawal"), app "Kaun sa doodh brand?" poochhta hai, andaaza nahi lagata.
  - "Hide and Seek", "Head and Shoulders" jaise naam ek hi item bante hain; "Lux and Surf" pehle ki tarah do.
  - Naya database is list se shuru hota hai. Purana database jismein sirf 20 sample items hain (jaise live site), use ye list ek baar apne-aap mil jaati hai. Jis dukaan ne apni list (Busy/Tally/Excel) daali hai, uski list nahi chhedi jaati.
  - Demo chips aur `demo.cmd` ke orders brand ke saath ("Aashirvaad atta", "basmati chawal", "Amul ghee"), taaki bina sawaal ke chalein.
- **Bol-ke-Poochho: awaaz se sawaal.** Order wale mic par hi poochho, app screen par likhta aur bolta hai. Ye niyamon se chalta hai, koi LLM nahi:
  - "Aaj kitne order baaki hain?" → kitne aur kis party ke, late aur thoda-gaya bhi.
  - "Sharma Traders ka order gaya kya?" → gaya (kab, kis gaadi se), thoda gaya (kitna gaya, kitna baaki), ya abhi nahi gaya (delivery kab, kya maal).
  - "Aaj kya jaana hai?" / "Kal ki loading?" → kitne order aur kul maal.
  - "Aaj kitne order aaye?"
  - Do Sharma hon to "Kaun si party?". Jis baat mein maatra ho ("Sharma ko 10 carton Lux"), wo hamesha order hai, sawaal nahi.
- **Kaun bol raha hai, saaf dikhta hai:** upar patti "🔊 App bol rahi hai…" ya "🎤 Ab boliye, main sun raha hoon"; mic par hari level bar, jo awaaz ke saath badhti hai.
- **Reload ke baad order wapas** (QA report 4, bug 10): "Order check karo" par reload hua to wahi order wapas khulta hai. Save hone ke baad nahi.
- Browser mein khud chala kar dekha (desktop aur 375px phone). Tests: **693 passed**.
