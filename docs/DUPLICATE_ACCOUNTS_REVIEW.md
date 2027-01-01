# Duplicate Accounts Review Guide (Production Data)

This guide lists all duplicate user accounts found after migrating our live data to the new backend. It is written for **Operations, Support, and Product teams** to review and confirm which accounts should be kept, merged, or archived.

---

## Why This Matters

In the older system, it was possible for a user to sign up **more than once using the same phone number** with two different email addresses.

In the new backend, **each active account must have a unique phone number for its role**. When two active profiles share the same phone number:
- The user **cannot log in with their phone number** (the system sees two matching accounts and returns an error).
- Bookings, notifications, wallet balances, or verification documents can end up split across two profiles.

**Important:** Archiving a duplicate does **not** delete historical data—we can move any verification documents, subscriptions, or wallet balances onto the account we keep before archiving the extra profile.

---

## Summary at a Glance

| Account Type | Duplicate Groups | Total Accounts Involved | Recommended Action |
|---|---:|---:|---|
| **Service Providers (Same Phone)** — Empty duplicates | 9 groups | 18 accounts | Archive the empty duplicate; keep the active/verified one |
| **Service Providers (Same Phone)** — Active + extra document | 3 groups | 6 accounts | Move the uploaded document to the active account, then archive the duplicate |
| **Service Providers (Same Phone)** — Needs team confirmation | 9 groups | 18 accounts | Team to confirm which email/profile to keep (and merge wallets/docs) |
| **Service Providers (Same Email)** — `kassahunwakuma@gmail.com` | 1 group | 3 accounts | 3 different people/phones share 1 email; confirm/update the email on the other 2 |
| **Customers (Same Phone)** | 1 group | 2 accounts | Both have zero orders/wallet; confirm which email to keep |
| **Handymen (Same Phone)** | 1 group | 2 accounts | Both have zero jobs; confirm which profile to keep |

---

## Part 1 — Service Providers: Clear Empty Duplicates (9 Groups)

In these 9 cases, one profile has verification documents, services, or wallet balance, while the duplicate profile has **no services, no bookings, no documents, and 0 ETB wallet balance**.

| Phone Number | Keep This Account | Archive This Duplicate | Why |
|---|---|---|---|
| `+251901016491` | **Biruk Sertsmedihn**<br>`birukserts166@gmail.com`<br>2 approved docs · 37 categories · Signed up Jun 3, 2026 | **Biruk Sertsmedhine**<br>`birukserts16@gmail.com`<br>Empty (0 docs, 0 services, 0 ETB) | Duplicate has no activity; kept account has approved verification documents. |
| `+251913273416` | **Mebrahten Gebreyohannes**<br>`mebrahten2020@gmail.com`<br>Activation paid · **486.52 ETB** · 1 active service (*Security System Installation*) · 3 approved docs | **SHEGE TECH PLC**<br>`shegetech@gmail.com`<br>Empty (0 docs, 0 services, 0 ETB) | Kept account is paid, active, verified, and has a live service + wallet balance. |
| `+251918266753` | **Tofek Mestofa**<br>`tofekmestofa11@gmail.com`<br>1 pending doc · Signed up May 13, 2026 | **Tofek mestofa**<br>`tmestofa7@gmail.com`<br>Empty (0 docs, 0 services, 0 ETB) | Duplicate created later with no activity or documents. |
| `+251941513286` | **Bantayehu Mandefro**<br>`bantayehuman1@gmail.com`<br>1 pending doc · Signed up May 12, 2026 | **Bantayehu Mandefro**<br>`bantayehuman@gmail.com`<br>Empty (0 docs, 0 services, 0 ETB) | Duplicate created later with no activity or documents. |
| `+251943379301` *(Internal / Test)* | **Melese3 Ayen3**<br>`ma3@gmail.com`<br>Activation paid · **964.03 ETB** · 4 tier payments · 2 approved docs | **Meleseeee Ayennnn**<br>`digayic988@asitrai.com`<br>Empty (0 docs, 0 services, 0 ETB) | Kept account holds the wallet balance, tier payments, and approved docs. |
| `+251966330425` | **Kalina Girma**<br>`kalinagirma450@gmail.com`<br>2 approved docs · 37 categories · Signed up May 27, 2026 | **Sisay Abebe**<br>`sisay6903@gmail.com`<br>Empty (0 docs, 0 services, 0 ETB) | Duplicate has no activity; kept account is verified. |
| `+251974460916` | **Henok Mengistu**<br>`shalomhenok212@gmail.com`<br>2 approved docs · 37 categories · Signed up May 29, 2026 | **Henok Mengistu**<br>`henok12mengistu@gmail.com`<br>Empty (0 docs, 0 services, 0 ETB) | Duplicate created 2 months later with no activity. |
| `+251989438998` | **Afomiya Ketema**<br>`afomiyaketema7@gmail.com`<br>0 docs/services (primary login email) · Signed up Jul 3, 2026 | **Afomiy Ketema**<br>`afomiyaketema3@gmail.com`<br>0 docs/services · Signed up Jul 2, 2026 | Both empty; `afomiyaketema7@gmail.com` is the active login email. |
| `+251991877785` | **Yared Getnet**<br>`yarecyabu@gmail.com`<br>2 approved docs · 37 categories · Signed up Jun 3, 2026 | **Yared Hasat**<br>`yaredyabu@gmail.com`<br>Empty (0 docs, 0 services, 0 ETB) | Duplicate has no activity; kept account is verified. |

---

## Part 2 — Service Providers: Clear Active Account, Move 1 Document (3 Groups)

In these 3 cases, there is a clear active/paid provider account, and the older duplicate only has **1 uploaded document** that can be moved to the active account before archiving.

| Phone Number | Keep This Account | Move Doc & Archive Duplicate | Action Needed |
|---|---|---|---|
| `+251913246073` | **Zerihun Getachew**<br>`gmakebel@gmail.com`<br>Activation paid · **242.78 ETB** · 2 tier payments · 0 docs | **Zerihun Getachew**<br>`gmakebel1@gmail.com`<br>Unpaid · 0 ETB · 1 unverified doc | Move the 1 document to `gmakebel@gmail.com`, then archive `gmakebel1@gmail.com`. |
| `+251941226734` | **Mesenbet Tsegaw**<br>`meseviva@gmail.com`<br>Activation paid · **96.53 ETB** · 1 active service (*Electric Installation*) · 3 approved docs · 1 payout method · 1 tier payment | **Mesenbet Tsegaw**<br>`meseviva@hotmail.com`<br>Unpaid · 0 ETB · 1 approved doc | Move the 1 document to `meseviva@gmail.com`, then archive `meseviva@hotmail.com`. |
| `+251978048796` | **Hannah Tamirat**<br>`tamirathanna7@gmail.com`<br>Activation paid · 2 approved docs · 40 categories | **Bereker Nasr**<br>`hanna7@gmail.com`<br>Unpaid · 1 approved doc · 34 categories | Move the 1 document (and categories) to `tamirathanna7@gmail.com`, then archive `hanna7@gmail.com`. *(Please confirm if `Bereker Nasr` is an internal test account.)* |

---

## Part 3 — Service Providers: Needs Team Review (9 Groups)

Please review these 9 groups and confirm which account should be kept. None of these 9 groups have any customer bookings yet.

| Phone Number | Option A | Option B | What the Team Needs to Decide |
|---|---|---|---|
| `+251943379304` *(Internal / Test)* | **Melese 5 Ayen 5**<br>`ma6@gmail.com`<br>Activation paid · **814.03 ETB** · 3 approved docs · 4 tier payments · 4 withdrawals · 1 payout method | **Melese Ayen**<br>`kamobor645@doefy.com` *(current login email)*<br>Activation paid · **242.78 ETB** · 1 tier payment · 0 docs | Both have wallet balances. Confirm keeping **Option A** (with **+242.78 ETB** merged → **1,056.81 ETB** total) and updating login email if needed. |
| `+251982264605` | **Yesuf A.**<br>`yesufanwaryes@gmail.com` *(current login email)*<br>0 ETB · 1 pending doc · **2 linked handymen** | **Masre Mule**<br>`masrimule2009@gmail.com`<br>**5.56 ETB** · 0 docs · 0 handymen | **Different names on same phone.** Confirm keeping **Option A** (Yesuf A.) and transferring the **5.56 ETB**, or whether Masre Mule is a separate person who needs a different phone number. |
| `+251943379300` *(Internal / Test)* | **Meles Ayen**<br>`admas.terefe.girma@gmail.com`<br>2 approved docs · 42 categories · 0 ETB | **Mele Chisolu**<br>`meleseayen2018@gmail.com` *(current login email)*<br>0 docs · 0 categories · 0 ETB | Confirm keeping **Option A** (has approved docs) or keeping Option B and moving the 2 docs to it. |
| `+251950271231` | **Kidus Embaye**<br>`kidusbahta43@gmail.com`<br>1 pending doc · Signed up May 19, 2026 | **Kidus Bahta**<br>`251950271231@phone.zemen.app` *(phone-only login, current login account)*<br>0 docs · Signed up Sep 26, 2026 | Same person who later signed in via phone OTP. Confirm keeping **Option A** (real email + doc) or Option B (moving the doc over). |
| `+251920171457` | **Tigiset Alemayhu**<br>`selamtege3@gmil.com` *(email typo)*<br>2 approved docs · 37 categories | **Tigist Alemayehu**<br>`selamtege3@gmail.com` *(correct email, current login email)*<br>2 pending docs · 0 categories | Same person (`gmil.com` typo vs `gmail.com`). Recommended: keep **Option B** (`gmail.com`), and move the 2 approved docs + 37 categories onto it. |
| `+251948773738` | **A H**<br>`m@g.com`<br>1 pending doc · Signed up May 24, 2026 (09:32) | **A H**<br>`a@gmail.com` *(current login email)*<br>2 pending docs · Signed up May 24, 2026 (09:46) | Appears to be an internal/test account. Recommended: keep **Option B** (`a@gmail.com`, 2 docs) and archive Option A. |
| `+251950398269` | **Abiyu Alebek**<br>`abiyualebel@gmail.com`<br>1 approved doc · 34 categories · Signed up May 14, 2026 (06:20) | **Abiyu Alebe**<br>`abiyualebel13@gmail.com` *(current login email)*<br>1 approved doc · 34 categories · Signed up May 14, 2026 (06:24) | Same person, signed up twice 4 minutes apart. Recommended: keep **Option B** (`abiyualebel13@gmail.com`) and archive Option A. |
| `+251951175959` | **Hana Tamirat**<br>`hannah78@gmail.com`<br>2 pending docs · Signed up Jun 13, 2026 (09:48) | **Hana Tame**<br>`hanna77@gmail.com` *(current login email)*<br>2 pending docs · Signed up Jun 13, 2026 (10:00) | Same person, signed up twice 12 minutes apart. Recommended: keep **Option B** (`hanna77@gmail.com`) and archive Option A. |
| `+251961203837` | **Kukusha Salo**<br>`kukushasallo21@gmail.com`<br>1 pending doc · Signed up May 14, 2026 | **Abdi Saliya**<br>`kukushasalo21@gmail.com` *(current login email)*<br>1 pending doc · Signed up May 20, 2026 | Two names, similar email (`sallo` vs `salo`). Confirm with provider which name/email is correct. |

---

## Part 4 — Service Providers Sharing One Email (`kassahunwakuma@gmail.com`)

Three separate provider accounts (with **different names and different phone numbers**) all have `kassahunwakuma@gmail.com` saved on their provider profile:

| Name | Phone Number | Profile Email | Login Email Used | Wallet & Activity | Notes |
|---|---|---|---|---|---|
| **Kassahun Wakuma** | `+251931575140` | `kassahunwakuma@gmail.com` | `kassahunwakuma@gmail.com` | **146.25 ETB** · Activation paid · 2 active services (*TV Repair*, *Washing Machine Maintenance*) · 3 docs · 2 tier payments | **Real owner of this email** |
| **tsehay ayele** | `+251993907681` | `kassahunwakuma@gmail.com` | `tsehaye22@gmail.com` | 0 ETB · Unpaid · 0 services · 2 docs | Profile email doesn't match login email (`tsehaye22@gmail.com`). |
| **Bereket Begashawu** | `+251912662711` | `kassahunwakuma@gmail.com` | `begashawubereket@gmail.come` | 0 ETB · Unpaid · 0 services · 3 docs | Profile email doesn't match login email (`begashawubereket@gmail.come` — `.come` typo). |

**Recommended Action:** Since their phone numbers are different, these do not block phone login, but **Support should confirm** whether `tsehay ayele` and `Bereket Begashawu` should have their profile emails corrected to their real emails (`tsehaye22@gmail.com` / `begashawubereket@gmail.com`) instead of `kassahunwakuma@gmail.com`.

---

## Part 5 — Customer & Handyman Duplicates

### Customer Duplicate (`1` Group)
| Phone Number | Account A | Account B | Activity & Recommendation |
|---|---|---|---|
| `+251965587189` | **Temu Shife**<br>`temutemu63@gmail.com` *(current login email)*<br>Signed up May 12, 2026 (21:52) | **Temu Shife**<br>`temutemu@gmail.com`<br>Signed up May 12, 2026 (21:50) | **Both have 0 bookings, 0 payments, 0 service requests, and 0 ETB wallet.** Recommended: keep `temutemu63@gmail.com` and archive `temutemu@gmail.com`. |

### Handyman Duplicate (`1` Group)
| Phone Number | Account A | Account B | Activity & Recommendation |
|---|---|---|---|
| `+251927429720` | **Fozia Kassa**<br>`foziakassa7@gmail.com` *(current login email)*<br>Status: Inactive (`active=False, isActive=False`) | **foziaa Kassa**<br>`foziakassa04@gmail.com`<br>Status: Partially active (`isActive=True`) | Both belong to the same provider and have **0 assigned jobs**. Please confirm which account to keep (the other will need to be removed or assigned a different phone number, as handyman profiles do not have an archive flag). |

---

## How to Submit Your Decisions

For each item in **Parts 3, 4, and 5** (and to confirm **Parts 1 & 2**), please reply with:
1. **Part 1 & 2:** Approve archiving the 9 empty duplicates and moving docs on the 3 clear groups? (Yes / Hold specific phones)
2. **Part 3:** For each of the 9 phones, confirm **Option A** or **Option B** (and confirm wallet merges for `+251943379304` and `+251982264605`).
3. **Part 4:** Should we update `tsehay ayele` and `Bereket Begashawu`'s profile emails away from `kassahunwakuma@gmail.com`?
4. **Part 5:** Confirm keeping `temutemu63@gmail.com` (Customer) and which `Fozia Kassa` row to keep (Handyman).
