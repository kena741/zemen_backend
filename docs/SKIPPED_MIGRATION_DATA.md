# Skipped & Non-Migrated Data Report

Complete inventory of all Supabase rows that were **not inserted** into Staging during the migration (`176` skipped/excluded/merged primary rows, `95` already-existing Staging rows preserved, `4` derived `likedUser` entries, and `2,255` Storage objects deferred).

## Overview

| Category | Count | Notes |
|---|---:|---|
| `auth.users` — Unlinked orphan accounts | 81 | No matching `customer`, `provider`, `handyman`, or `admin` row |
| `auth.users` — Merged / Staging-collision accounts | 33 | `23` intra-Supabase duplicates + `10` Staging email/phone collisions (remapped) |
| `customer_referral_source` | 25 | Table not in Staging (skipped by decision) |
| `customers_service` | 6 | Orphan rows (`customer_id` missing in `customer`) |
| `customer_service_details` | 24 | Orphan rows (parent `customers_service` missing in Supabase or skipped) |
| `service_offer` | 1 | Invalid or missing FK reference |
| `review_customer` | 1 | `serviceId` is `NULL` |
| `chat` → `chat_messages` | 5 | Unresolvable or self `senderId`/`receiverId` |
| `chat_inbox` → `chat_participants` | 10 | Collapsed into `8` bidirectional pairs (`16` participant rows) or unresolvable actors |
| `service."likedUser"` → `service_likes` *(derived)* | 4 | Unresolvable actor UUIDs |
| Already in Staging (`ON CONFLICT DO NOTHING`) | 95 | `58` `sub_category`, `12` `documents`, `7` `category`, `5` `admin_role`, `2` `banner`, `1` `app_settings`, plus `10` `users` counted above |
| `storage.objects` *(deferred)* | 2,255 | `betegnabucket` (`2,249`), `feedback` (`4`), `public-assets` (`2`) |

---

## 1. Skipped `auth.users` — Unlinked Orphans (81 rows)

These `auth.users` rows had no linked profile in `customer`, `provider`, `handyman`, or `admin` (`--orphan-auth-policy skip`).

| `auth.users.id` | Email | Phone | Anonymous | Deleted At | Created At |
|---|---|---|---|---|---|
| `68a4699a-f0b9-45b3-ac10-6a5c4d4deec1` | fitaawd@gmail.com |  | False |  | 2026-05-12 07:00:48.875769+00:00 |
| `8f5f7e7a-416a-4346-8df8-d2a4e2cd388e` | meirafmafi2@gmail.com |  | False |  | 2026-05-13 10:57:58.853352+00:00 |
| `1e03f082-0510-4b25-a926-534499b66851` | bereketzelalem.x@gmail.com |  | False |  | 2026-05-13 18:57:33.280626+00:00 |
| `44f7a731-c838-4f9e-9807-7eb6de51953b` | brukbezabh03@gmail.com |  | False |  | 2026-05-14 04:59:47.253302+00:00 |
| `05757bfc-02ea-4d4e-9701-162f2e34c0a7` | biruksolomon.ts@gmail.com |  | False |  | 2026-05-14 15:24:07.140511+00:00 |
| `336f7308-d580-41b8-9e3c-d59b33f3f7c1` | gebiali38@gmail.com |  | False |  | 2026-05-14 21:06:43.589691+00:00 |
| `6f3e33cc-168c-4416-8f86-240650d64fcc` | gudamg1590@gmail.com |  | False |  | 2026-05-15 07:08:36.375770+00:00 |
| `f9c4d034-2a33-41fa-a139-cb17ece93c55` | hagosgere1214@gmail.com |  | False |  | 2026-05-15 08:06:18.197074+00:00 |
| `97c58167-1b8f-4674-842e-f716cbe48b70` | yaredteshome33@gmail.com |  | False |  | 2026-05-18 14:22:05.121846+00:00 |
| `45eb7498-e9e9-4e8d-bd9b-5a01b2804bb5` | gebiali38@gmail.con |  | False |  | 2026-05-19 11:53:41.752549+00:00 |
| `5a6f9f60-f8a0-43fa-9ed7-6ef2f66d123c` | gebiali33@gmail.con |  | False |  | 2026-05-19 11:54:58.665424+00:00 |
| `f14a3735-5591-4f32-8f93-a6daa28a4570` | hamdanamir355@gmail.com |  | False |  | 2026-05-19 14:28:20.233869+00:00 |
| `e1439252-e9a5-4378-b000-b4446df6fade` | zemenservice@gmail.com |  | False |  | 2026-05-20 08:13:08.122940+00:00 |
| `51f3027d-c467-4a1f-ab2c-2c94f7abd755` | robel@gmail.com |  | False |  | 2026-05-21 12:07:01.216758+00:00 |
| `3f1412a1-fe39-4ccd-9b64-f708467c2324` | am@gmail.com |  | False |  | 2026-05-24 06:45:20.384095+00:00 |
| `17813c47-4b78-4484-95ef-8cddb6aa77b7` | anwarousman4@gmail.com |  | False |  | 2026-05-25 16:10:44.604098+00:00 |
| `0c472226-4956-4531-9c01-dfff3db727f6` | meleseayen2016@gmail.com |  | False |  | 2026-05-26 18:23:00.933381+00:00 |
| `80431b3a-7fc2-4706-9bcb-cbfb1c3ca785` | belay641@gmail.com |  | False |  | 2026-05-31 11:20:48.321688+00:00 |
| `9d34dcf1-deaf-48de-a0c9-d1c5a394baf0` | zebibamohammed@aau.edu.et |  | False |  | 2026-06-05 15:18:24.242956+00:00 |
| `7e9fb028-c159-4ded-8077-8b8db8084c64` | zebibamohammed896@gmail.com |  | False |  | 2026-06-09 13:13:58.059136+00:00 |
| `773f9af8-d245-45c4-b4f5-fbe73667519b` | smartlink880@gmail.com |  | False |  | 2026-06-10 20:17:11.852329+00:00 |
| `5b60a4d8-8ce0-4451-bdcd-2c9636a8f8e9` | wesennegn374@gmail.com |  | False |  | 2026-06-15 09:04:14.202546+00:00 |
| `67d9b182-f851-45d9-9e8c-89e53c982ae0` | kena.girma@gmail.com |  | False |  | 2026-06-16 10:59:38.713243+00:00 |
| `10519f67-5079-4c6a-949c-57ad4d9b8800` | yy@gmail.com |  | False |  | 2026-06-17 11:38:52.418999+00:00 |
| `ba5092a7-6d36-4128-b6a9-52e47b23c629` | hh.nnn@gh.bn |  | False |  | 2026-06-17 13:24:05.517677+00:00 |
| `4e5cf671-e62e-453e-9ff7-bc20ac824e05` | dghej@gsheh.djr |  | False |  | 2026-06-18 07:47:13.789703+00:00 |
| `3c5bd3b3-15e9-4fd6-9d3a-635ff5ff5640` | lenchotedila535@gmail.com |  | False |  | 2026-06-23 11:47:55.114720+00:00 |
| `b6653709-a566-4c4b-b1ba-a31945376bef` | parked+orphan-foziakassa-1793971100626@zemen.app |  | False |  | 2026-06-24 08:46:12.700837+00:00 |
| `82977071-8649-48f1-9f27-d7d6a2bf1eac` | foziakassa44@gmail.com |  | False |  | 2026-06-25 09:06:12.938008+00:00 |
| `e47fb9f5-d69b-4695-8df6-fdb1219a76f1` | foziakassa49@gmail.com |  | False |  | 2026-06-25 09:06:39.956128+00:00 |
| `e01f8da8-c05d-41f4-aeea-d030e1c5610c` | fozisa49@gmail.com |  | False |  | 2026-06-25 09:07:08.624184+00:00 |
| `4f96b825-813a-41cc-a313-390e57db3d4d` | foziakassa07@gmail.com |  | False |  | 2026-06-25 11:53:17.932219+00:00 |
| `0c0ec679-b89f-4714-a1ca-c5e9b3afe24d` | ggz@gmail.com |  | False |  | 2026-06-25 13:44:23.733270+00:00 |
| `19fca439-b234-4346-8612-30a68f214aea` | melese.ayen.dev@gmail.com |  | False |  | 2026-06-27 20:27:14.257713+00:00 |
| `7b0e29ec-d3fa-43b0-9ef5-50a29b9c100f` | hailukebede231@gmail.com |  | False |  | 2026-06-29 20:09:54.023769+00:00 |
| `a899a625-8236-4306-844f-6c2dec522eb7` | knardos500@gmail.con |  | False |  | 2026-06-30 09:15:36.407893+00:00 |
| `5bc0acca-524b-4abf-8533-3426a56322e8` | abc@gmail.com |  | False |  | 2026-06-30 10:27:41.623626+00:00 |
| `42173615-7f78-4bd0-ae98-2125c473b232` | afomiaketema3@gmail.com |  | False |  | 2026-06-30 19:28:05.877204+00:00 |
| `f5be42a4-3c7d-49bb-8d15-7167c5f38009` | eshetubiru77@gmail.com |  | False |  | 2026-07-01 11:20:52.023815+00:00 |
| `bfa606dc-821f-4446-866e-a627b9d3104c` | dohosa1732@asitrai.com |  | False |  | 2026-07-02 11:57:58.385102+00:00 |
| `64d99a44-dd8a-4b97-9f59-33365ec8f183` | volatip468@asitrai.com |  | False |  | 2026-07-02 12:02:12.881484+00:00 |
| `97ef2fc3-ac8d-4fd6-b2ef-aa0e855bac77` | veceset153@heavty.com |  | False |  | 2026-07-02 12:03:52.319905+00:00 |
| `dd94e26d-0303-44ca-a444-8c8d263469ba` | yilmad752@gmail.com |  | False |  | 2026-07-02 14:26:29.421693+00:00 |
| `0846b81d-f8ce-4e3d-9bd1-d0e3d8a21a92` | pesepe4511@asitrai.com |  | False |  | 2026-07-03 07:48:32.728739+00:00 |
| `31544722-69e6-4685-94ca-2862d71f9640` | mamey17709@asitrai.com |  | False |  | 2026-07-03 08:11:47.486152+00:00 |
| `77d523b5-76fa-4b8c-85db-1cb970858ab7` | bb@gmail.com |  | False |  | 2026-07-03 10:41:49.413735+00:00 |
| `265f941b-0f81-478a-8929-3e8e5080529b` | daniteferi1990@gmail.com |  | False |  | 2026-07-06 10:11:30.603151+00:00 |
| `c91ee057-f2d7-43e7-b3f9-bb0d67fda853` | amanueldn07@gmail.com |  | False |  | 2026-07-07 10:14:55.483345+00:00 |
| `ab32a862-e0f8-4085-acb3-ae5f80247ece` | leulayalew71@gmail.com |  | False |  | 2026-07-08 06:43:21.228826+00:00 |
| `e801cac6-c7dd-4e92-99cb-3185ca43cf98` | zemenservice26@gmail.com |  | False |  | 2026-07-09 12:16:15.232678+00:00 |
| `867c31ea-f045-43b7-be30-37c6bdcc2f16` | foziaka@gmail.com |  | False |  | 2026-07-10 07:25:55.088667+00:00 |
| `b44ae837-8484-4e34-a893-4a646505f657` | gerid16524@ezimb.com |  | False |  | 2026-07-10 08:08:18.265353+00:00 |
| `c2222f93-4bd7-4aae-b6b9-dfe2a1459abb` | xabix41293@acoxs.com |  | False |  | 2026-07-10 11:13:20.253166+00:00 |
| `a936d770-9b30-467a-9d60-f30597e8583c` | shumihabtamu63@gmail.com |  | False |  | 2026-07-10 19:31:27.809983+00:00 |
| `90ab81fe-7381-439a-b4db-53f9042e2ce9` | dovete5506@fisedo.com |  | False |  | 2026-07-14 08:59:08.082254+00:00 |
| `840a6ac6-aa24-4775-878e-4f907ee8c0f8` | pdgs2@web-library.net |  | False |  | 2026-07-14 11:58:08.406083+00:00 |
| `f5f7920a-8a9e-4d18-946f-02a9f2f80eac` | 19mh5@web-library.net |  | False |  | 2026-07-14 11:59:18.357645+00:00 |
| `826f7b8e-68ed-4e7f-ba1f-7981fcf76d03` | zemen.service4@gmail.com |  | False |  | 2026-07-14 13:12:53.555305+00:00 |
| `1e557389-65f3-4322-a159-005ed87c1489` | ebsame@gmail.com |  | False |  | 2026-07-21 09:08:16.170685+00:00 |
| `e99784cf-63bd-4aac-b4f8-02e99ce3d7d1` | johnnygfg@gmail.com |  | False |  | 2026-07-23 13:32:37.424431+00:00 |
| `0f0f1dc8-952d-4f62-a133-37a7cb3da4f3` | 251926544558@phone.zemen.app |  | False |  | 2026-07-29 11:52:11.538713+00:00 |
| `40d44bde-2fd9-4524-b173-85f78df87c96` | gg@fb.co |  | False |  | 2026-09-04 07:44:36.848433+00:00 |
| `9cf3f582-d550-45d0-8d7b-64faf599e3b4` | gvg@fb.co |  | False |  | 2026-09-04 07:54:33.955721+00:00 |
| `0da110d2-db37-49a9-aed5-48915476bcb7` | fg@gmail.com |  | False |  | 2026-09-04 11:33:04.756698+00:00 |
| `cad1d048-0fae-4421-99e8-41b71e93c69f` | yccy@gmail.com |  | False |  | 2026-09-09 06:10:55.632499+00:00 |
| `4aa25177-f7e6-4755-8cdc-c111f5d2b775` | thomaswarsamo2025@gmail.com |  | False |  | 2026-09-14 11:06:54.578284+00:00 |
| `7c2b6afa-19e5-4766-b69d-c6660800d5b1` | kaleabmivhaele@gmail.com |  | False |  | 2026-09-22 10:43:52.959165+00:00 |
| `949309b6-445b-4e86-a50c-7455247e9a3a` | kalabmikeale@gmail.com |  | False |  | 2026-09-22 10:44:42.092183+00:00 |
| `58bba253-d392-4740-a595-fd3dcf17b4d2` | tGdPb222KsHAiPvLTTyIm2VO21jTTK-roA00n7JByc8 | aEhT39vxXg_mSBO | False | 2026-11-19 08:33:29.065018+00:00 | 2026-10-06 12:37:33.632643+00:00 |
| `2030b2a0-c6a8-44f3-99f3-943e53e645a4` | walelgntesfu4@gmail.com |  | False |  | 2026-10-09 07:05:52.187434+00:00 |
| `acd9fc99-b6e5-4695-ab46-ca985198c212` | tigst12@gmail.com |  | False |  | 2026-10-09 07:06:49.177791+00:00 |
| `d89379f1-f0b8-4bfb-9ec8-0ae124f0d576` | amanuelbera1@gmail.com |  | False |  | 2026-10-09 07:08:23.418736+00:00 |
| `19b7228d-3fdb-4529-8bbc-3ef5d6518b68` | meleseayen2015@gmail.com |  | False |  | 2026-10-20 07:40:01.066884+00:00 |
| `a8c003ed-8bbf-48d6-a85c-eb230d0edcc5` | bezawithabtamu355@gmail.com |  | False |  | 2026-10-22 09:39:40.758153+00:00 |
| `c3889c4d-d5d8-4a37-ae9b-fb3f85818c6d` | megersanaol12@gmail.com |  | False |  | 2026-10-22 18:24:06.865338+00:00 |
| `30aaae03-7935-48bf-94cf-355c4c8bb1e1` | megersanaol122@gmail.com |  | False |  | 2026-10-22 18:24:28.425331+00:00 |
| `ec893ce0-d01a-4f14-b10a-723c2f1de091` | kalkidanarega42@gmail.com |  | False |  | 2026-10-27 11:29:21.620058+00:00 |
| `3554c8ab-6bdf-4515-86f5-c14528a694e6` | kgirma@gmail.com |  | False |  | 2026-10-30 11:32:49.715844+00:00 |
| `0b6e6650-7ae8-4019-a838-b626beeb0faa` | daniel@gmail.com |  | False |  | 2026-11-19 08:16:30.024813+00:00 |
| `960a871a-5cde-4630-aec2-2b07edac1f0b` | daniy234@email.com |  | False |  | 2026-11-19 08:19:02.790273+00:00 |
| `7a8974ab-22dc-49f3-9d63-c34ba2434791` | yordanos.girmay@ethiotelecom.et |  | False |  | 2026-11-30 08:51:39.021318+00:00 |

## 2. Remapped / Merged `auth.users` (33 rows: `23` Duplicates + `10` Staging Collisions)

Not inserted as duplicate `users` rows; instead, their linked profile `user_id`s were remapped to the canonical/existing `users.id`.

| Supabase `auth.users.id` | Email | Phone | Deleted At | Mapped To Staging `users.id` |
|---|---|---|---|---|
| `8f802ab7-f005-44f9-975e-8dc4f470902c` | bantayehuman@gmail.com |  |  | `3f5ee1c9-2f7d-4100-a1b9-a4192f5eab8b` |
| `7bbf13de-2069-4e0c-a32d-d72c1d8df6c7` | temutemu@gmail.com |  |  | `bb0018ab-1b7e-4316-9128-2830a9bb84fb` |
| `f36780c2-7a00-4177-9172-9332aca01637` | masrimule2009@gmail.com |  |  | `7fdf9951-2734-43ff-98e0-c4edfb8f246e` |
| `990a1db5-4958-47e5-ba95-b87b37b6540f` | abiyualebel@gmail.com |  |  | `39fda0f9-7fe9-4fed-bab2-afeb59ee2c11` |
| `8a74bbba-e3c6-483e-a91c-be4fec1db326` | kukushasallo21@gmail.com |  |  | `0144d906-0e30-44a9-acae-eeb5bac8b21d` |
| `9ccc6cae-0bfb-4eab-8d4a-c6e8ebfb1deb` | gmakebel1@gmail.com |  |  | `e7f8b3ae-b43b-4955-8f2e-05e39adf9798` |
| `02cf5600-4cde-41e6-9d25-ad27d5c9f654` | kidusbahta43@gmail.com |  |  | `d7725d58-e5f0-400c-9a11-d0e2897476f5` |
| `10e0a174-c2bb-4777-a9bf-cfaffda8d672` | shegetech@gmail.com |  |  | `7d78da49-3046-4d88-8600-48240b91b32f` |
| `ac05ddd2-2b74-4942-b38a-fe50a230a95e` | hanna7@gmail.com |  |  | `26fe51df-e309-4e5c-82fa-c3c053056d82` |
| `8fa9f456-e2d3-49d4-ab4a-f6a153af7664` | meseviva@hotmail.com |  |  | `510395d9-aa1d-47b6-8def-f1c0e18639ea` |
| `75093c6e-31dc-4451-8b1f-d376ec3469b8` | m@g.com |  |  | `11721c19-f3ba-4c24-8262-729806834251` |
| `8aea00f1-c424-40d4-88f2-054a689728c1` | sisay6903@gmail.com |  |  | `e3d189fd-5d24-4306-a1ad-2eef4101edeb` |
| `07fb8d2e-bcd8-48c0-b950-424de475acdf` | henok12mengistu@gmail.com |  |  | `cacb7fd8-4d3e-482c-9bf6-831d20d70b73` |
| `88bce7d1-6954-4636-8885-de7795f7ab2c` | birukserts16@gmail.com |  |  | `2347f811-3f7d-4b81-8b64-0b8f3a9356dc` |
| `f02b57ed-2164-462a-84e5-a89fcd60b22c` | yaredyabu@gmail.com |  |  | `aa51363d-010c-4c24-bea3-beada098b652` |
| `d1de64bd-7ea5-413d-8bb5-4242c55fa9f5` | admas.terefe.girma@gmail.com |  |  | `5010c463-e291-4cc7-b152-b758857f8580` |
| `b9fb5dc1-62af-44fb-994d-45dceb2708a4` | selamtege3@gmil.com |  |  | `2d1ca7ba-285a-4907-b320-f9f28fa7ecc0` |
| `d0df48a7-212e-4749-9f0e-6cea6c8c680d` | hannah78@gmail.com |  |  | `0d4bea22-e377-42e3-891b-988050499e76` |
| `f45034f9-9e7f-4393-9ff4-a2a7eb071456` | foziakassa04@gmail.com |  |  | `56dd65f7-c725-4c47-91be-a55b6dfcb709` |
| `bc4b6845-ad16-4eb5-bc47-7bfff5958845` | digayic988@asitrai.com |  |  | `aefd8d71-4b9f-41de-8491-518ae31b6b9f` |
| `ba40cbea-43f7-471e-be8d-2d2eff5981bc` | ma6@gmail.com |  |  | `233d015f-df64-446c-ace1-a9ac9bb9cd62` |
| `09dc35a2-899b-42a9-86f1-3763f8649676` | ccd@gmail.com |  |  | `d62da412-a0f0-4e70-be75-cf34b79e2668` |
| `c8c9906e-dfb3-409c-8290-913e24d9de0c` | afomiyaketema3@gmail.com |  |  | `39e94357-1a28-4128-8386-06b47fc29713` |
| `3d4b1b61-51c0-4818-9aaa-21366dd2e21b` | tmestofa7@gmail.com |  |  | `20901b70-6087-4215-bf00-d55790ed6992` |
| `96ad978d-70c2-4361-8e06-26ca1d2eed4d` | gdh@gmail.com |  |  | `325d5e3c-116d-4196-855c-08f75975fcbf` |
| `97d687e8-4c2d-41a1-853c-48a2fc783e70` | meleseayen2000@gmail.com |  |  | `a8f7a183-1361-4571-a0cd-57cf4c110847` |
| `167b7eda-b9c7-4e39-9409-5d4bb9f9e2f4` | hh@gmail.com |  |  | `ae26bf63-38f0-4ecb-9add-cee0c29c1458` |
| `8a8f7b79-d371-4a7e-b140-162da35cc5cc` | foziakassa19@gmail.com |  |  | `79878b34-5add-48e9-a543-d4cd11000d4c` |
| `1a8510bc-ae50-44c8-b171-888b0463446f` | 251927429720@phone.zemen.app |  |  | `eb4561e5-78d1-4798-92b5-9ea96a8ffa1e` |
| `e60e86b3-70d5-4918-aa55-729ab111dfd8` | 251941024355@phone.zemen.app |  |  | `6d8d1cef-3555-40c9-82a2-90c2795b086d` |
| `607b3dd8-7702-46dd-9e4f-da8cd8d34004` | xayay47569@lovadio.com |  |  | `19ef17f7-1a14-48d1-b971-979e72d91223` |
| `2a67f200-14ae-4cdc-9c3e-158f52e16710` | 251912323811@phone.zemen.app |  |  | `c20530e7-d729-43ed-b71a-ef7d9dd3cdf3` |
| `a52f69e1-8bf1-4bbc-b0ab-013740d4aa05` | 251943379308@phone.zemen.app |  |  | `93fa5cbe-fe9a-481e-bc41-f16c767bfdaf` |

## 3. `customer_referral_source` (25 rows — Table Skipped)

| `id` | `customer_id` | `source` | `other_source` | `created_at` |
|---|---|---|---|---|
| `a47e057c-a6a4-4eb8-af8c-90404d486171` | `8a8f7b79-d371-4a7e-b140-162da35cc5cc` | telegram |  | 2026-11-17 07:36:55.127929+00:00 |
| `25a66253-cd67-4a28-95f1-a38162abe88b` | `5008c3d8-9c2e-4aa5-bab4-f4604097dc8a` | call_centers |  | 2026-11-18 12:17:32.122579+00:00 |
| `4c923872-d1f7-4b1c-bb8e-82f419960961` | `2960944f-9c42-4073-aaa2-7e8cf11932f1` | tiktok |  | 2026-11-19 08:44:39.118106+00:00 |
| `64a40187-97d6-47d5-aafc-9d3b5077d188` | `a52f69e1-8bf1-4bbc-b0ab-013740d4aa05` | tiktok |  | 2026-11-19 09:23:18.190602+00:00 |
| `531da801-fdb8-445f-867b-68d25b5999ff` | `f576999d-c876-49c8-bc5c-3e1f891b6a6e` | call_centers |  | 2026-11-20 04:43:23.660693+00:00 |
| `c86db00c-ccc9-4d65-837b-4f70a0303ddf` | `09bcc716-8bf4-4d46-9ca9-8de047cb73dd` | friend |  | 2026-11-22 13:22:58.767756+00:00 |
| `3f3b485c-5805-4af5-bea3-80981ce364f8` | `0054ee19-5bde-4e07-99da-745b4e98c0f4` | telegram |  | 2026-11-23 13:33:28.431902+00:00 |
| `ec25d56a-7ff7-4393-bdc1-3e5917a7e755` | `35d8d0f9-6ab2-4e13-b5e8-fbc0ca8f126c` | tiktok |  | 2026-11-25 17:35:10.119299+00:00 |
| `72d4e712-a736-4df7-9209-e2b3458548db` | `321fd67b-1ed8-4323-8235-27178406da3b` | tiktok |  | 2026-11-26 12:42:37.467779+00:00 |
| `46505930-fc5e-42c3-85d3-f630a1afb60d` | `25735865-4382-4ba8-beb1-d448756e21eb` | tiktok |  | 2026-11-26 14:25:18.613600+00:00 |
| `68edfc13-0f2a-4a2f-b0f9-a0ad2ee7e026` | `67c98205-de8c-47d4-8b58-f8dbd6fef6c7` | other |  | 2026-12-01 09:50:31.308251+00:00 |
| `58b4a47b-3baf-4270-82a0-b3db3ba69633` | `0eac18a5-8c22-4b8c-9864-1a777d7b0a19` | telegram |  | 2026-12-03 17:04:07.735639+00:00 |
| `4090f1f0-b047-4240-b5b4-7bb8ae4fe9e5` | `47546ab7-0d60-4e2b-af3d-d901d7f64fde` | telegram |  | 2026-12-06 22:39:54.476807+00:00 |
| `ef319c6a-3e45-450d-85d4-ca87b77ee820` | `3102dde1-08e9-41a1-85d6-16c54139edd6` | other |  | 2026-12-08 11:10:55.142077+00:00 |
| `04333b25-4234-4c27-bea5-e0b40160ca44` | `2a67f200-14ae-4cdc-9c3e-158f52e16710` | tiktok |  | 2026-12-09 10:26:44.633786+00:00 |
| `8e7b7005-c238-4d28-9625-748ea6460eb4` | `40f95042-c42d-4a02-9a6a-faa2c9555238` | tiktok |  | 2026-12-11 18:18:52.284951+00:00 |
| `65d14f25-a283-4374-bf07-03a0c88a476c` | `28f7d406-b109-49fd-a0e9-24a554ea2418` | linkedin |  | 2026-12-12 16:57:07.221511+00:00 |
| `12f9e109-9c54-4ca8-b454-02a779450951` | `1d0777af-d083-4dd1-ac63-bfdb2bc2d6b6` | telegram |  | 2026-12-15 11:40:18.986829+00:00 |
| `c916b5f0-5abe-4aeb-bfe0-20a56c1b2b9f` | `fd956b60-af65-4c07-b9e0-aa7181a86a4e` | tiktok |  | 2026-12-16 18:28:32.463528+00:00 |
| `6fe57024-c14a-48fd-9916-7459ef56da56` | `638bad5d-418b-4a8b-9978-ece7cc830269` | tiktok |  | 2026-12-17 15:03:47.541122+00:00 |
| `f00c847c-a020-4da6-8f9d-95876c20985d` | `18782eff-509c-4961-9b71-2358d0c2da8a` | telegram |  | 2026-12-18 12:35:34.431431+00:00 |
| `c78f3635-38cc-452e-95d3-78d7ad7767b0` | `e9dee8c0-3e2c-451b-a289-6af2e0c070a9` | tiktok |  | 2026-12-19 02:46:46.237209+00:00 |
| `9452a92d-2e0a-4068-8882-13e6385bd98a` | `3e748c49-20ba-4072-b10a-0c856f1eb759` | tiktok |  | 2026-12-19 05:10:03.360294+00:00 |
| `b1eee2dd-75d3-4b38-9332-2f2fce8fa270` | `85c58ee7-27db-4130-9ca5-3f5ff6dff439` | other |  | 2026-12-19 10:22:13.163313+00:00 |
| `400dd62e-d8bf-48d3-90fe-b243f91e5205` | `83a05956-bf06-43b9-85fd-1148264857aa` | tiktok |  | 2026-12-19 16:03:16.475389+00:00 |

## 4. Skipped `customers_service` (6 orphan rows)

| `id` | Missing `customer_id` | `created_at` |
|---|---|---|
| `44212024-7179-4251-a0dc-010f05abe1ca` | `53b30ab1-3b55-420d-af29-af4f22589742` | 2026-05-11 14:38:49.059007+00:00 |
| `15f05c7b-2dd2-4f6c-ac0d-da18322a6f6e` | `2918eb34-3653-49fa-aa3a-d32b36a0f8fe` | 2026-05-11 17:03:02.457465+00:00 |
| `2ae6a034-6b2e-4d82-b0bc-cc427ad7bdd9` | `08b9fdcc-39ec-4eff-8294-d118fdc00d56` | 2026-05-11 19:02:59.256991+00:00 |
| `e34df553-140c-4a54-a690-2c1ffaabe8fe` | `4c07f4c4-e19b-4de8-8a08-38fa1610d2cb` | 2026-05-11 21:55:11.098614+00:00 |
| `3c5b3700-4ddf-4813-a6e3-727ea8dee0df` | `159bcd23-8f41-437f-8b59-5f68c99c94b3` | 2026-05-13 07:14:22.754037+00:00 |
| `984cfce6-7541-441b-97c9-5efbf279dd28` | `bbfac76b-5b06-47d2-9cf3-53ac3f45e720` | 2026-05-13 20:19:03.113477+00:00 |

## 5. Skipped `customer_service_details` (24 orphan rows)

| `id` | `customer_service_id` | `service_name` |
|---|---|---|
| `84894e6f-c329-40b4-8cb0-4e1145f91584` | `44212024-7179-4251-a0dc-010f05abe1ca` | ዲሽ ገጠማ ፣ቧንቧ ዝርጋታ፣ኤሌትሪክ ምጣድ እስቶቭ ፣ |
| `e90897a1-cad3-4b58-9c1f-7b846923a9cc` | `15f05c7b-2dd2-4f6c-ac0d-da18322a6f6e` | General electrical electronics maintenance  |
| `0c41e3bb-f1a1-4bf1-aac6-84ea34e2a5ec` | `2ae6a034-6b2e-4d82-b0bc-cc427ad7bdd9` | Electrical |
| `e0afb62e-b420-4c0b-a672-fe2ccfa7ef90` | `e34df553-140c-4a54-a690-2c1ffaabe8fe` | የኤሌክትሪክ ምጣድና ስቶቭ ጥገና |
| `dbd9f076-1ba0-4ef5-96d2-57f47cd676d2` | `c3b44859-e1dd-44f0-9e7d-2bb2cce6b7c1` | Fountain and art work |
| `6bfd475a-1370-41e1-b2a7-5d70096a5797` | `3c5b3700-4ddf-4813-a6e3-727ea8dee0df` | Home Electrical Repair |
| `b06762eb-d01e-436f-9813-4ca648808070` | `cdcccfa5-29bc-4838-b2c0-f6e896e696e8` | Sidrana Security camera  |
| `78501689-ab5d-43bb-98fa-07f1118739f9` | `237b146c-a1b8-4458-9ea6-93d783221fad` | Ghjgffdd |
| `c5f35b7d-4891-42ca-a51f-754432672346` | `3c5b3700-4ddf-4813-a6e3-727ea8dee0df` | Home Electrical Repair |
| `753af1e1-b36b-4cbe-995c-9ecd9c350508` | `984cfce6-7541-441b-97c9-5efbf279dd28` | Smart security enginering  |
| `17689d30-d0e3-4739-a3b8-deb0e5526b2d` | `cdcccfa5-29bc-4838-b2c0-f6e896e696e8` | Sidrana Security camera  |
| `ed2c960a-c59e-4194-a3f1-f6ef0789484d` | `a686cace-6015-446c-ab1b-3e11ca9f07e5` | የመጋረጃ ባለሙያ  |
| `5609cca7-e010-4981-ac3f-81985e5c9df5` | `a686cace-6015-446c-ab1b-3e11ca9f07e5` | የመጋረጃ ባለሙያ  |
| `6c081466-9789-499c-98a4-d8d141d9e2ba` | `a686cace-6015-446c-ab1b-3e11ca9f07e5` | የመጋረጃ ባለሙያ  |
| `c1c05e6e-02d6-4d74-8874-0d82563b8579` | `5ddc2f19-25e4-4234-b161-ec70d93117f8` | MD maintenance service  |
| `6de5978f-7d6f-4335-b444-a0324c7eb18b` | `751887a2-ef3a-4722-a940-4cbbbcbc27cc` | Maintainance and any home materials fix |
| `25555bd2-e441-4f1b-9b2f-2badfa664415` | `751887a2-ef3a-4722-a940-4cbbbcbc27cc` | Paint artist |
| `6f74820f-7170-44f5-8d5d-5319df8b25dc` | `d3983ad5-b22c-4852-9839-dff7abb1a34a` | Catering |
| `65f427ee-8c82-42ef-80ba-6fb3a730b8ef` | `d3983ad5-b22c-4852-9839-dff7abb1a34a` | Gg |
| `e1701c25-5947-4ee4-8213-5753c2edaa9b` | `29130048-aea0-4be6-b6db-0dd73619acfb` | Software development tt |
| `41c81e5b-b93f-4dd9-8b67-16af282b0d71` | `8d4288ba-a7f4-4e08-b76c-7b758f300b14` | Electrical Installation & Maintenance |
| `83cc4915-6395-48d1-8ab7-4f286c279da2` | `8d4288ba-a7f4-4e08-b76c-7b758f300b14` | CCTV Camera Installation ( ድህንነት ካሜራ ገጠማ)  |
| `6472bb25-0c7d-446a-bab8-fb6c2a0d6906` | `d7b285a5-8523-465d-9036-f2d1cf815a6a` | Logo Design |
| `075c4f0b-8cb3-4467-b84b-ced8947a3547` | `d7b285a5-8523-465d-9036-f2d1cf815a6a` | Test Service |

## 6. Skipped `service_offer` (1 row)

| `id` | `service_id` | `customer_id` | `provider_id` | `status` |
|---|---|---|---|---|
| `0df0ca08-ea6f-43b1-a42b-db46279880af` | `12260228-d51e-4373-bceb-0fd853231834` | `8a8f7b79-d371-4a7e-b140-162da35cc5cc` | `2e59797a-db9b-4485-afa8-69a54c9bd42f` | rejected |

## 7. Skipped `review_customer` (1 row)

| `id` | `serviceId` | `customerId` | `rating` |
|---|---|---|---|
| `86c0cb14-167b-4526-95c8-d0356742c6c5` | `None` | `8a8f7b79-d371-4a7e-b140-162da35cc5cc` | 5.0 |

## 8. Skipped `chat` Messages (5 rows)

| `chatID` | `senderId` | `receiverId` | `type` | `created_at` |
|---|---|---|---|---|
| `fcea34a1-fbe9-447e-a836-23b334bf34b9` | `2e59797a-db9b-4485-afa8-69a54c9bd42f` | `35c6fced-8b7c-4f91-a475-3d63d4129e98` | text | 2026-06-18 08:37:06.348859+00:00 |
| `6dad7ba4-fad3-4991-a4dd-3b0acc387147` | `2e59797a-db9b-4485-afa8-69a54c9bd42f` | `0098d72b-5558-4893-bbb8-ebadca9eb1e6` | text | 2026-07-08 11:45:57.350303+00:00 |
| `e524762d-0f44-4d29-8d38-3d013aa7a7f0` | `b6653709-a566-4c4b-b1ba-a31945376bef` | `2e59797a-db9b-4485-afa8-69a54c9bd42f` | text | 2026-07-06 13:32:02.323302+00:00 |
| `4659d6a7-196e-47ed-a8ec-08e851a57f62` | `null` | `174a4998-3442-4c79-ab63-6d25b0b29fe5` | text | 2026-08-10 11:25:22.355152+00:00 |
| `33d6fb32-d7b0-4ed7-bf8c-66cad758070d` | `null` | `8920c5eb-69f4-490a-aa1a-70ecc5eedfda` | text | 2026-11-13 09:25:35.010412+00:00 |

## 9. Skipped `service."likedUser"` Entries (4 entries)

| `service_id` | `serviceName` | Unresolvable Actor ID |
|---|---|---|
| `c82933d9-dd51-4443-9294-0d7ccf278501` | የሕፃናት እንክብካቤ ( Child Care & Babysitting ) | `867c31ea-f045-43b7-be30-37c6bdcc2f16` |
| `20a14f81-90dd-44ff-9fe2-324db9ef873b` | የቦይለር ገጠማ ( Boiler Repair ) | `58bba253-d392-4740-a595-fd3dcf17b4d2` |
| `6ec09ef1-d5a7-4b11-a366-d6bc402e2260` | የኤሌክትሪክ ዝርጋታ ( Electric Installation ) | `b6653709-a566-4c4b-b1ba-a31945376bef` |
| `645e979d-cbdf-468c-8f6e-98972e569cda` | Chef - test | `b6653709-a566-4c4b-b1ba-a31945376bef` |

## 10. Tables Skipped Entirely (`16` tables)

- `customer_referral_source` (`25` rows — listed in section 3 above)
- `subscriptions` (`0` rows in Supabase; legacy Stripe schema incompatible with Staging's `3` plan-definition rows)
- `14` empty Supabase tables (`0` rows each): `admin_documents`, `bank_details`, `booking_document`, `document_deliveries`, `feedback`, `notifications`, `opportunities`, `opportunity_stage_history`, `page_views`, `provider_analytics`, `provider_availability_weekly`, `provider_blocked_dates`, `provider_customer`, `telebir_devices`
