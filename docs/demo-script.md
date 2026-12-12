# Bol-ke-Order: finale demo script (13 Dec 2026)

Lagbhag 6 minute ka core demo, phir jury ke sawaal. Har order ki line 10 Dec ko demo data pe app mein chala ke dekhi gayi hai (`demo.cmd` ka fresh data): app wahi jawab deta hai jo neeche likha hai. Line badli to dobara jaanch lo.

## Ek din pehle aur subah

- [ ] Laptop charge, charger, phone hotspot on (Sarvam ke liye internet chahiye; bina internet type/paste chalta hai aur Hindi awaaz bhi bolti hai).
- [ ] `demo.cmd` double-click → "Checks" mein sab `[ok]` → Chrome mein http://localhost:8000. **Har run fresh data banata hai**: stage se theek pehle ek baar chalao, phir band mat karo.
- [ ] Home par "Practice order" ka tick **hata hua** ho (practice order Busy file mein nahi jaata).
- [ ] Busy 21 khol ke **BKO Demo Traders** company kholo, phir minimize. (Busy ka ".NET 3.5" wala message aaye to OK.)
- [ ] Mic test: "Order bolo" daba ke ek line bolo. Hall mein shor ho to phone/laptop mic munh ke paas.
- [ ] Backup recording (neeche) laptop par khuli tab mein ready.
- [ ] Browser zoom 125% taaki jury padh sake.

## 0. Shuru (30 sec): dard

> "Bharat ki wholesale dukaanon mein zyada order phone pe aate hain. Staff sunta hai, parchi pe likhta hai, phir wahi order dobara Busy mein type hota hai. Ek order do baar likha jaata hai, aur galti truck jaane ke baad pata chalti hai: maal wapas, bhaada dobara.
> Jis wholesaler se humne baat ki, unke din ke lagbhag 20 phone order hain; chhota order likhne mein 2 minute, bada 5-10 minute. Order pehle se *bola hua* hai. To hum awaaz ko hi input bana dete hain."

## 1. Order bolo (90 sec): app kabhi guess nahi karta

Home tab → **"Order bolo"** daba ke rakho (ya ek tap = lock) aur bolo:

> **"ABC wale ko 10 carton sabun, 5 carton tel, kal bhej dena"**

App bolega: *"ABC Traders, 10 carton soap, 5 carton tel, delivery kal. Kaun sa soap brand?"*

Jury se: "Sabun kaunsa, tel kaunsa? Ye guess nahi karta, poochhta hai. Screen pe left mein jo suna, right mein jo samjha."

Jawab bolo: **"Lux"** → *"Lux Soap, 10 carton. Kaun sa tel brand?"* → **"Fortune"** → *"Fortune Refined Oil, 5 carton. Sahi hai?"*

Galti sudhaaro: **"nahi, Lux aath carton"** → *"Lux Soap ab 8 carton."*. "Poora order dobara nahi bolta, sirf jo badla." Poora sunna ho to **"pura order sunao"**.

(12 Dec se: har jawab ke baad app sirf badlaav bolti hai, aur "tel" pe Fortune khud nahi chunti. QA report ke baad.)

**"haan pakka"** (ya ✔ Haan, pakka) → parchi ban gayi. 💬 WhatsApp / 🖨 Print dikhao (sirf dikhana, bhejna nahi).

## 2. Trust (60 sec): teen chhote sawaal

Har ek ke baad ← Peeche / + Naya order. Jitna time ho utne karo:

| Bolo | App kya karta hai | Jawab |
|---|---|---|
| "Sharma ji ko 6 bori cheeni parso" | "Kaun sa party? Sharma Traders ya Sharma General Store?" | button **Sharma General Store** dabao |
| "Gupta ji ko 10 ya 12 carton Maggi kal" | "Maggi Noodles 10 ya 12 carton? Kitna?" | "12" |
| "Sharma Traders ko 2 peti sabun kal" | "Kaun sa soap brand?" Lux / Lifebuoy / Dettol | button dabao, ya bolo "Lifebuoy wala" / "doosra" / "2". Quantity 2 hi rahegi |

Line: "Galat order dheere order se bura hai. Isliye order ke raaste mein koi LLM nahi: same shabd, same order, har baar. Dukaan ke apne shabd confirm ke baad seekhta hai."

## 3. Repeat aur dispatch (45 sec)

> **"Jain brothers ko pichhla wala hi bhej do"** → *"Pichla order #2… Delivery kab?"* → **"kal"** → haan pakka.

Dispatch tab → mic:

> **"Order 6 gaya, rickshaw se"** (pehla bola hua ABC order; fresh `demo.cmd` mein wo #6 hota hai)

Thoda maal bhi awaaz se (time ho to): **"Order 5 mein se 2 carton Maggi tempo se gaya"** → *"Order 5 ABC Traders mein se 2 carton Maggi Noodles tempo se gaya. Baaki rahega 5 carton Tata Tea 1kg, 1 carton Maggi Noodles. Pakka?"* → haan pakka. Order 5 pending rehta hai, sirf baaki maal ke saath; ↩ Wapas lo se undo.

"ABC ka maal gaya" bologe to app poochhega kaunsa order, kyunki demo mein ABC ka ek purana order bhi khula hai. Ye bhi theek hai: "dekhiye, yahan bhi guess nahi."

Home par order wala mic (ya Home ka chip 🗣) → **"Aaj kitne order baaki hain?"** → app bol ke batata hai kitne aur kis party ke (fresh `demo.cmd` mein: "Aaj bhejne wala koi order baaki nahi. Aage ke 5 order baaki hain: ..."). Phir **"Jain brothers ka order gaya kya?"** → gaya / thoda gaya / abhi nahi, maal ke saath. "Seth ji ko screen dekhne ki zaroorat nahi, poochh lo." (12 Dec raat ka feature; Busy wale hisse se pehle 20 second.)

Mentor apne items bole (Clinic Plus, Red Label, Haldiram Bhujia, doodh): catalog mein 208 kirana items hain. "Doodh" jaise shabd par app brand poochhega; list ke bahar ka naam ("Rooh Afza") bola to "list mein nahi mila" aur "Naya item banao", koi bekaar naam nahi. Busy/Tally ke hisse mein wahi items bolo jo demo company mein hain (Busy/Tally mein kirana masters import karne ke baad sab chalenge; `docs/finale-plan.md` section 3).

## 4. Seedha Busy mein bill (90 sec): sabse bada point

> "Ab wo kaam jo dukaan ka sabse zyada time khaata hai: Busy mein dobara type karna."

Orders tab → **⬇ Aaj ke Busy bills** → box dikhata hai kitne bill banenge, bill ki date (demo: 01-04-2026, Busy demo copy sirf April leti hai), aur jo nahi gaye wo kyun. → **File download karo**.

Busy (BKO Demo Traders) → Administration → Data Export Import → Data Export/Import (XML) → **Import Data** → `...` se Downloads ki `busy-sales-….DAT` → OK (Sale: n dikhega) → OK → **"Add New Voucher" par tick zaroor lagao** (bina tick ke bhi Busy "Successfully" bolti hai, par bill nahi judta; 12 Dec ko dekha) → Import → **Yes** → *"Data has been imported Successfully"*.

> "Party, item, quantity, unit Busy ke apne naam se. Bill number Busy deta hai. Rate aur discount dukaan har bill pe khud lagati hai, isliye wo hum chhoote nahi: staff bill khol ke rate daal ke save karta hai."

(Time ho to: Display → Sales register / Day Book mein naye bill dikhao.)

**Tally wali dukaan ho to (30 sec, chahein to):** Orders → **⬇ Aaj ke Tally bills** → download. (Busy aur Tally ka hisaab alag hai: Busy file lene ke baad bhi Tally box mein wahi orders aate hain. "⬇ Aaj ki sheet (Excel)" sirf dekhne ke liye hai, usse bill nahi banta.) → TallyPrime (BKO Demo Traders) → Import → Transactions → XML → file → *"Import completed successfully"* → Day Book mein bill, rate Tally ke item ke selling price se. "Busy ho ya Tally, dono mein seedha bill." (Tally ko apne aap dobara mat kholna; Tally pehle se khula rakho. 12 Dec shaam ki rehearsal ke 2-2 bill dono demo companies mein hain: Busy 1 aur 2/2026-27, Tally Sales 7 aur 8. Stage se pehle hata do, ya jury ko "kal ki rehearsal" bata ke dikhao.)

## 5. Business (45 sec)

- **Kaun dega paisa:** dukaan ka maalik. Interview wale wholesaler ne lagbhag **₹2,000 saal** bola aur apni dukaan mein test ke liye haan kaha.
- **Kharcha:** paid sirf Sarvam: sunna (lagbhag ₹30 ghante ki awaaz; 20 second ka order ≈ **17 paise**) aur "ritu" awaaz mein bolna (≈ ₹3 per 1,000 akshar; fixed lines ek baar bana kar dobara chalti hain). Sarvam band ho to browser ki free speech recognition aur Piper ki free Hindi awaaz; type/paste hamesha.
- **Kahan tak:** Busy India mein 6 lakh+ businesses use karte hain (Busy ka apna figure); hum Busy aur Tally dono ki file mein seedha bill dete hain. Pehle 3 dukaanein pilot.
- **Pilot numbers:** _[shop din ho gaya ho to Pilot tab → 🖨 One-page report se asli numbers: kitne order, kitne pehli baar sahi, kitna time. Nahi hua to seedha bolo: "agla kadam ek poora din asli dukaan mein; tab tak ye numbers nahi bolenge."]_

## 6. Band (15 sec)

> "Order bolo, app padh ke sunaye, 'haan pakka', aur shaam ko ek file se saare bill Busy mein. Parchi bhi, Busy bhi, aur koi order dobara type nahi."

## Jury ke sawaal (chhote jawab)

- **Shor mein?** Hold-to-talk, read-back har line ka; samajh na aaye to "Awaaz saaf nahi aayi, dobara bolein". Phone mic shor mein abhi poora test nahi hua — sach bolo.
- **LLM kyun nahi?** Order ka raasta plain code: testable, har baar same. 707 automated tests har change pe chalte hain.
- **Call recording?** Upload ho sakti hai (WhatsApp voice note, call); customer ki consent zaroori, app yaad dilata hai.
- **Busy ke alawa?** TallyPrime bhi: "⬇ Aaj ke Tally bills" se seedha sales voucher (rate Tally ke selling price se). List Excel template se bhi; "⬇ Aaj ki sheet (Excel)" sirf dekhne ke liye. Busy pehla kyunki pilot dukaan Busy pe hai.
- **Data kahan?** Dukaan ke apne server/laptop pe SQLite; PIN ke peeche; backup/restore Pilot tab se.
- **Rate kyun nahi?** Pilot dukaan ke bills mein rate aur discount har bill pe alag the (item master se ek bhi match nahi hua), isliye app rate nahi bharta.

## Kuch atke to

| Dikkat | Kya karo |
|---|---|
| Mic/internet nahi | ⌨ Order type karo ya 📋 Call transcript paste karo: wahi parsing, wahi read-back |
| App ne galat suna | ← Peeche, text theek karo, Samjho → |
| Busy import ruka | Box mein "left out" wajah padho; nahi to backup screenshot `Downloads\bko-demo\busy-demo-cmd-imported.jpg` |
| Laptop hi dikkat | Backup screen recording chalao; live link https://deltaxtool.online (PIN `data\vps-pin.txt` mein; stage pe screen pe mat dikhana) |
| Demo data gadbad | `demo.cmd` band karke dobara chalao (fresh data, 5 seed order wapas). Pilot tab ka Demo reset **mat** use karo: wo seed order bhi mita deta hai, phir "Order 6" aur Jain ka "pichhla wala" nahi chalenge |

## Backup recording (pehle se banao)

Isi script ka 1, 3 aur 4 hissa ek baar laptop pe record karo (Windows: Snipping Tool → Record, ya Win+Alt+R Xbox Game Bar). 3-4 minute, awaaz ke saath. Laptop aur pendrive dono pe rakho.
