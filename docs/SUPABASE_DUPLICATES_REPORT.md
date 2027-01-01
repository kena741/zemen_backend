# Supabase Account & Data Duplication Audit

Audit of duplicate accounts, conflicting phone/email identifiers, and other duplicate records in the Supabase database for account review and cleanup.

## Summary

| Category | Duplicate Groups / Count | Impact |
|---|---:|---|
| `provider` — Duplicate normalized `phoneNumber` (unarchived) | **21** phone numbers (42 accounts) | Multiple active provider accounts share the same phone number with different emails/`user_id`s; breaks unique phone login/lookup |
| `provider` — Duplicate normalized `email` (unarchived) | **1** email (3 accounts) | Multiple active provider profiles share the same email address |
| `customer` — Duplicate normalized `phone` (unarchived) | **1** phone number (2 accounts) | Multiple active customer accounts share the same phone number with different emails/`user_id`s |
| `handyman` — Duplicate normalized `phoneNumber` | **1** phone number (2 accounts) | Multiple handyman accounts share the same phone number |
| Malformed / whitespace phone numbers (`customer` & `provider`) | **5** accounts (`2` provider, `3` customer) | Trailing newlines, spaces, bidi control characters, or two numbers in one field |
| Profile email vs `auth.users` email mismatch | **7** accounts (`4` customer, `3` provider) | Profile `email` differs from the linked `auth.users.email` |
| `verify_documents` — Duplicate `(providerId, documentId)` | **3** groups | Same document type uploaded multiple times for one provider |
| `service` — Duplicate `(provider_id, serviceName)` (unarchived) | **1** group | Same provider has two active services with identical names |

*(Checks with `0` duplicates in Supabase: `auth.users` duplicate email, `auth.users` duplicate phone, `customer` duplicate email, `handyman` duplicate email, `admin` duplicate `user_id`, `blog_post.slug`, `category` name, `sub_category` name per category, `service.slug`, `companies.provider_id`, `payments.provider_ref`, `service_tier_payment.tx_ref`, and `provider_payment_methods` `(providerID, accountNumber)`.)*

---

## 1. `provider` Duplicate Phone Numbers (21 phone numbers / 42 accounts)

Active (`archived_at IS NULL`) `provider` rows in Supabase sharing the same normalized Ethiopian phone number across separate `auth.users` accounts:

| Normalized Phone | `provider.id` | `user_id` | Name | Email | Raw `phoneNumber` | Created At |
|---|---|---|---|---|---|---|
| `+251901016491` | `88bce7d1-6954-4636-8885-de7795f7ab2c` | `88bce7d1-6954-4636-8885-de7795f7ab2c` | Biruk Sertsmedhine | birukserts16@gmail.com | `0901016491` | 2026-06-03 21:20:31.571685+00:00 |
| `+251901016491` | `2347f811-3f7d-4b81-8b64-0b8f3a9356dc` | `2347f811-3f7d-4b81-8b64-0b8f3a9356dc` | Biruk Sertsmedihn | birukserts166@gmail.com | `0901016491` | 2026-06-03 21:36:29.720471+00:00 |
| `+251913246073` | `9ccc6cae-0bfb-4eab-8d4a-c6e8ebfb1deb` | `9ccc6cae-0bfb-4eab-8d4a-c6e8ebfb1deb` | Zerihun Getachew | gmakebel1@gmail.com | `0913246073` | 2026-05-18 14:42:04.915321+00:00 |
| `+251913246073` | `e7f8b3ae-b43b-4955-8f2e-05e39adf9798` | `e7f8b3ae-b43b-4955-8f2e-05e39adf9798` | Zerihun Getachew | gmakebel@gmail.com | `0913246073` | 2026-08-05 08:25:13.704869+00:00 |
| `+251913273416` | `10e0a174-c2bb-4777-a9bf-cfaffda8d672` | `10e0a174-c2bb-4777-a9bf-cfaffda8d672` | SHEGE TECH  PLC | shegetech@gmail.com | `913273416` | 2026-05-19 12:50:27.480868+00:00 |
| `+251913273416` | `7d78da49-3046-4d88-8600-48240b91b32f` | `7d78da49-3046-4d88-8600-48240b91b32f` | Mebrahten Gebreyohannes | mebrahten2020@gmail.com | `913273416` | 2026-05-19 12:51:26.168260+00:00 |
| `+251918266753` | `20901b70-6087-4215-bf00-d55790ed6992` | `20901b70-6087-4215-bf00-d55790ed6992` | Tofek Mestofa | tofekmestofa11@gmail.com | `918266753` | 2026-05-13 18:26:39.913070+00:00 |
| `+251918266753` | `3d4b1b61-51c0-4818-9aaa-21366dd2e21b` | `3d4b1b61-51c0-4818-9aaa-21366dd2e21b` | Tofek mestofa | tmestofa7@gmail.com | `918266753` | 2026-07-04 19:10:14.820146+00:00 |
| `+251920171457` | `b9fb5dc1-62af-44fb-994d-45dceb2708a4` | `b9fb5dc1-62af-44fb-994d-45dceb2708a4` | Tigiset Alemayhu | selamtege3@gmil.com | `0920171457` | 2026-06-07 22:23:05.947551+00:00 |
| `+251920171457` | `2d1ca7ba-285a-4907-b320-f9f28fa7ecc0` | `2d1ca7ba-285a-4907-b320-f9f28fa7ecc0` | Tigist Alemayehu | selamtege3@gmail.com | `0920171457` | 2026-06-07 22:40:25.626007+00:00 |
| `+251941226734` | `8fa9f456-e2d3-49d4-ab4a-f6a153af7664` | `8fa9f456-e2d3-49d4-ab4a-f6a153af7664` | Mesenbet Tsegaw | meseviva@hotmail.com | `941226734` | 2026-05-23 15:24:43.845581+00:00 |
| `+251941226734` | `510395d9-aa1d-47b6-8def-f1c0e18639ea` | `510395d9-aa1d-47b6-8def-f1c0e18639ea` | Mesenbet Tsegaw | meseviva@gmail.com | `941226734` | 2026-06-05 08:25:06.544259+00:00 |
| `+251941513286` | `3f5ee1c9-2f7d-4100-a1b9-a4192f5eab8b` | `3f5ee1c9-2f7d-4100-a1b9-a4192f5eab8b` | Bantayehu Mandefro | bantayehuman1@gmail.com | `941513286` | 2026-05-12 19:55:06.917534+00:00 |
| `+251941513286` | `8f802ab7-f005-44f9-975e-8dc4f470902c` | `8f802ab7-f005-44f9-975e-8dc4f470902c` | Bantayehu  Mandefro | bantayehuman@gmail.com | `941513286` | 2026-08-05 07:57:07.894920+00:00 |
| `+251943379300` | `d1de64bd-7ea5-413d-8bb5-4242c55fa9f5` | `d1de64bd-7ea5-413d-8bb5-4242c55fa9f5` | Meles Ayen | admas.terefe.girma@gmail.com | `943379300` | 2026-07-02 16:01:24.930054+00:00 |
| `+251943379300` | `5010c463-e291-4cc7-b152-b758857f8580` | `5010c463-e291-4cc7-b152-b758857f8580` | Mele Chisolu | meleseayen2018@gmail.com | `943379300\n` | 2026-07-15 09:33:53.720868+00:00 |
| `+251943379301` | `aefd8d71-4b9f-41de-8491-518ae31b6b9f` | `aefd8d71-4b9f-41de-8491-518ae31b6b9f` | Melese3 Ayen3 | ma3@gmail.com | `943379301` | 2026-06-11 20:15:45.848819+00:00 |
| `+251943379301` | `bc4b6845-ad16-4eb5-bc47-7bfff5958845` | `bc4b6845-ad16-4eb5-bc47-7bfff5958845` | Meleseeee Ayennnn | digayic988@asitrai.com | `943379301` | 2026-07-03 08:23:29.583954+00:00 |
| `+251943379304` | `ba40cbea-43f7-471e-be8d-2d2eff5981bc` | `ba40cbea-43f7-471e-be8d-2d2eff5981bc` | Melese 5 Ayen 5 | ma6@gmail.com | `943379304` | 2026-06-11 23:12:27.394133+00:00 |
| `+251943379304` | `233d015f-df64-446c-ace1-a9ac9bb9cd62` | `233d015f-df64-446c-ace1-a9ac9bb9cd62` | Melese Ayen | kamobor645@doefy.com | `943379304` | 2026-07-02 14:43:38.056011+00:00 |
| `+251948773738` | `75093c6e-31dc-4451-8b1f-d376ec3469b8` | `75093c6e-31dc-4451-8b1f-d376ec3469b8` | A H | m@g.com | `948773738` | 2026-05-24 09:32:36.935342+00:00 |
| `+251948773738` | `11721c19-f3ba-4c24-8262-729806834251` | `11721c19-f3ba-4c24-8262-729806834251` | A H | a@gmail.com | `948773738` | 2026-05-24 09:46:46.439379+00:00 |
| `+251950271231` | `02cf5600-4cde-41e6-9d25-ad27d5c9f654` | `02cf5600-4cde-41e6-9d25-ad27d5c9f654` | Kidus Embaye | kidusbahta43@gmail.com | `950271231` | 2026-05-19 12:40:43.511240+00:00 |
| `+251950271231` | `d7725d58-e5f0-400c-9a11-d0e2897476f5` | `d7725d58-e5f0-400c-9a11-d0e2897476f5` | Kidus  Bahta | 251950271231@phone.zemen.app | `950271231` | 2026-09-26 06:54:35.132269+00:00 |
| `+251950398269` | `990a1db5-4958-47e5-ba95-b87b37b6540f` | `990a1db5-4958-47e5-ba95-b87b37b6540f` | Abiyu Alebek | abiyualebel@gmail.com | `950398269` | 2026-05-14 06:20:03.579450+00:00 |
| `+251950398269` | `39fda0f9-7fe9-4fed-bab2-afeb59ee2c11` | `39fda0f9-7fe9-4fed-bab2-afeb59ee2c11` | Abiyu  Alebe | abiyualebel13@gmail.com | `950398269` | 2026-05-14 06:24:01.342637+00:00 |
| `+251951175959` | `d0df48a7-212e-4749-9f0e-6cea6c8c680d` | `d0df48a7-212e-4749-9f0e-6cea6c8c680d` | Hana Tamirat | hannah78@gmail.com | `951175959` | 2026-06-13 09:48:17.671746+00:00 |
| `+251951175959` | `0d4bea22-e377-42e3-891b-988050499e76` | `0d4bea22-e377-42e3-891b-988050499e76` | Hana Tame | hanna77@gmail.com | `951175959` | 2026-06-13 10:00:36.796041+00:00 |
| `+251961203837` | `8a74bbba-e3c6-483e-a91c-be4fec1db326` | `8a74bbba-e3c6-483e-a91c-be4fec1db326` | Kukusha Salo | kukushasallo21@gmail.com | `961203837` | 2026-05-14 22:32:57.441779+00:00 |
| `+251961203837` | `0144d906-0e30-44a9-acae-eeb5bac8b21d` | `0144d906-0e30-44a9-acae-eeb5bac8b21d` | Abdi Saliya | kukushasalo21@gmail.com | `961203837` | 2026-05-20 14:25:11.539680+00:00 |
| `+251966330425` | `8aea00f1-c424-40d4-88f2-054a689728c1` | `8aea00f1-c424-40d4-88f2-054a689728c1` | Sisay  Abebe | sisay6903@gmail.com | `966330425` | 2026-05-25 19:11:12.657320+00:00 |
| `+251966330425` | `e3d189fd-5d24-4306-a1ad-2eef4101edeb` | `e3d189fd-5d24-4306-a1ad-2eef4101edeb` | Kalina Girma | kalinagirma450@gmail.com | `966330425` | 2026-05-27 18:50:35.731667+00:00 |
| `+251974460916` | `cacb7fd8-4d3e-482c-9bf6-831d20d70b73` | `cacb7fd8-4d3e-482c-9bf6-831d20d70b73` | Henok Mengistu | shalomhenok212@gmail.com | `974460916` | 2026-05-29 20:04:38.942204+00:00 |
| `+251974460916` | `07fb8d2e-bcd8-48c0-b950-424de475acdf` | `07fb8d2e-bcd8-48c0-b950-424de475acdf` | Henok Mengistu | Henok12mengistu@gmail.com | `974460916` | 2026-07-31 11:38:55.995506+00:00 |
| `+251978048796` | `26fe51df-e309-4e5c-82fa-c3c053056d82` | `26fe51df-e309-4e5c-82fa-c3c053056d82` | Hannah  Tamirat | tamirathanna7@gmail.com | `978048796` | 2026-05-18 04:42:21.224050+00:00 |
| `+251978048796` | `ac05ddd2-2b74-4942-b38a-fe50a230a95e` | `ac05ddd2-2b74-4942-b38a-fe50a230a95e` | Bereker Nasr | hanna7@gmail.com | `978048796` | 2026-05-21 14:53:49.248997+00:00 |
| `+251982264605` | `7fdf9951-2734-43ff-98e0-c4edfb8f246e` | `7fdf9951-2734-43ff-98e0-c4edfb8f246e` | Yesuf A. | yesufanwaryes@gmail.com | `982264605` | 2026-05-14 22:03:02.524737+00:00 |
| `+251982264605` | `f36780c2-7a00-4177-9172-9332aca01637` | `f36780c2-7a00-4177-9172-9332aca01637` | Masre Mule | masrimule2009@gmail.com | `982264605` | 2026-08-04 12:00:03.459575+00:00 |
| `+251989438998` | `c8c9906e-dfb3-409c-8290-913e24d9de0c` | `c8c9906e-dfb3-409c-8290-913e24d9de0c` | Afomiy Ketema | afomiyaketema3@gmail.com | `989438998` | 2026-07-02 17:18:52.534323+00:00 |
| `+251989438998` | `39e94357-1a28-4128-8386-06b47fc29713` | `39e94357-1a28-4128-8386-06b47fc29713` | Afomiya  Ketema | afomiyaketema7@gmail.com | `989438998` | 2026-07-03 11:14:11.856018+00:00 |
| `+251991877785` | `f02b57ed-2164-462a-84e5-a89fcd60b22c` | `f02b57ed-2164-462a-84e5-a89fcd60b22c` | Yared Hasat | yaredyabu@gmail.com | `991877785` | 2026-06-03 21:21:11.267578+00:00 |
| `+251991877785` | `aa51363d-010c-4c24-bea3-beada098b652` | `aa51363d-010c-4c24-bea3-beada098b652` | Yared  Getnet | yarecyabu@gmail.com | `991877785` | 2026-06-03 22:06:22.248042+00:00 |

## 2. `provider` Duplicate Emails (1 email / 3 accounts)

| Normalized Email | `provider.id` | `user_id` | Name | Raw Email | Phone | Created At |
|---|---|---|---|---|---|---|
| `kassahunwakuma@gmail.com` | `617566fc-f7b6-43be-9a6e-9aafeb7a244d` | `617566fc-f7b6-43be-9a6e-9aafeb7a244d` | tsehay ayele | kassahunwakuma@gmail.com | `993907681` | 2026-07-16 02:39:18.859083+00:00 |
| `kassahunwakuma@gmail.com` | `1793cf4b-f098-4c85-8209-071c58c2376b` | `1793cf4b-f098-4c85-8209-071c58c2376b` | Bereket Begashawu | kassahunwakuma@gmail.com | `912662711` | 2026-07-20 02:19:09.798276+00:00 |
| `kassahunwakuma@gmail.com` | `b1555bea-8a9b-4341-ad73-24ac757e9b04` | `b1555bea-8a9b-4341-ad73-24ac757e9b04` | Kassahun Wakuma | kassahunwakuma@gmail.com | `931575140` | 2026-11-12 05:42:22.483304+00:00 |

## 3. `customer` Duplicate Phone Numbers (1 phone number / 2 accounts)

| Normalized Phone | `customer.id` | `user_id` | Name | Email | Raw `phone` | Created At |
|---|---|---|---|---|---|---|
| `+251965587189` | `7bbf13de-2069-4e0c-a32d-d72c1d8df6c7` | `7bbf13de-2069-4e0c-a32d-d72c1d8df6c7` | Temu  Shife | temutemu@gmail.com | `965587189` | 2026-05-12 21:50:47.986733+00:00 |
| `+251965587189` | `bb0018ab-1b7e-4316-9128-2830a9bb84fb` | `bb0018ab-1b7e-4316-9128-2830a9bb84fb` | Temu Shife | temutemu63@gmail.com | `0965587189` | 2026-05-12 21:52:25.684970+00:00 |

## 4. `handyman` Duplicate Phone Numbers (1 phone number / 2 accounts)

| Normalized Phone | `handyman.id` | `user_id` | `provider_id` | Name | Email | Raw `phoneNumber` | Active / `isActive` | Created At |
|---|---|---|---|---|---|---|---|---|
| `+251927429720` | `88e51053-1d20-49c9-a832-1c961b37c732` | `56dd65f7-c725-4c47-91be-a55b6dfcb709` | `2e59797a-db9b-4485-afa8-69a54c9bd42f` | Fozia Kassa | foziakassa7@gmail.com | `927429720` | False / False | 2026-06-17 07:56:52.712228+00:00 |
| `+251927429720` | `a925f9ad-d619-47a4-a59a-541e25db2d91` | `f45034f9-9e7f-4393-9ff4-a2a7eb071456` | `2e59797a-db9b-4485-afa8-69a54c9bd42f` | foziaa Kassa | foziakassa04@gmail.com | `927429720` | False / True | 2026-06-17 08:30:08.080211+00:00 |

## 5. Profile Email vs `auth.users` Email Mismatches (7 accounts)

| Table | Profile `id` | `user_id` | Name | Profile Email | `auth.users.email` | Phone |
|---|---|---|---|---|---|---|
| `customer` | `e626b0bc-d085-4038-aa41-7ebf4de63019` | `e626b0bc-d085-4038-aa41-7ebf4de63019` | Melese Customer | meleseayen2016@gmail.com | mc@gmail.com | `943379302\n` |
| `customer` | `60a8a968-4d24-4dad-9190-afa2bf969b78` | `60a8a968-4d24-4dad-9190-afa2bf969b78` | Some One | someone123@gmail.com | maedinbelayali@gmail.com | `922575990` |
| `customer` | `8a8f7b79-d371-4a7e-b140-162da35cc5cc` | `8a8f7b79-d371-4a7e-b140-162da35cc5cc` | Fozia Kassa | foziakassa07@gmail.com | foziakassa19@gmail.com | `725087692` |
| `customer` | `2960944f-9c42-4073-aaa2-7e8cf11932f1` | `2960944f-9c42-4073-aaa2-7e8cf11932f1` | Melese1 Ayen1 | deleted_2960944f-9c42-4073-aaa2-7e8cf11932f1@deleted.local | oTYCOxaGVUAcuX2M-7KPjEewKqwU5bxo3mZt0gYpw3A | `deleted_2960944f-9c42-4073-aaa2-7e8cf11932f1` |
| `provider` | `617566fc-f7b6-43be-9a6e-9aafeb7a244d` | `617566fc-f7b6-43be-9a6e-9aafeb7a244d` | tsehay ayele | kassahunwakuma@gmail.com | tsehaye22@gmail.com | `993907681` |
| `provider` | `1793cf4b-f098-4c85-8209-071c58c2376b` | `1793cf4b-f098-4c85-8209-071c58c2376b` | Bereket Begashawu | kassahunwakuma@gmail.com | begashawubereket@gmail.come | `912662711` |
| `provider` | `57b09edd-2524-4b4d-a2ac-699c348a6e07` | `57b09edd-2524-4b4d-a2ac-699c348a6e07` | Gah Sys | yjy@gmail.com | yCqAmHRzTE91sT9hGmGxwU1vdYrQmpE18KLjYPHSYbU | `991732568` |

## 7. Other Table Duplications in Supabase

### `verify_documents` — Duplicate `(providerId, documentId)` (3 groups)

| `providerId` | `documentId` | Row Count |
|---|---|---:|
| `c0ba9de7-80c1-41fa-81e8-5f871dae7bfd` | `3b643a11-95c7-4ad7-a95a-4919bff968a2` | 2 |
| `1ebb7708-05be-405b-a42b-03700cb094c2` | `c5e6498c-02a1-41d9-a89f-28d2ae4cf10d` | 2 |
| `c0ba9de7-80c1-41fa-81e8-5f871dae7bfd` | `faa289e8-99d0-4ebd-a887-5dbcfa64fdeb` | 2 |

### `service` — Duplicate `(provider_id, serviceName)` (1 group)

| `provider_id` | Normalized `serviceName` | Row Count |
|---|---|---:|
| `de7f695e-860a-43af-af5a-d2c68a287f5c` | electric installation | 2 |
