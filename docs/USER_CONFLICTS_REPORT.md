# Staging User & Phone Conflict Report

Generated from live read-only inspection of the Staging database after the Supabase migration.

## Summary

These conflicts can raise `sqlalchemy.exc.MultipleResultsFound` on login or phone lookup because `customer_repo.get_by_user_id`, `provider_repo.get_by_user_id`, `provider_repo.get_by_phone`, `handyman_repo.get_by_user_id`, and `handyman_repo.get_by_phone` call `scalar_one_or_none()`.

- **Duplicate `user_id` in `customer` (unarchived)**: **4** `user_id`s (8 rows)
- **Duplicate `user_id` in `provider` (unarchived)**: **23** `user_id`s (46 rows)
- **Duplicate `user_id` in `handyman`**: **1** `user_id` (2 rows)
- **Duplicate `phoneNumber` in `provider` (unarchived)**: **24** phone numbers (48 rows)
- **Duplicate `phoneNumber` in `handyman`**: **1** phone number (2 rows)
- **Duplicate `phone` in `customer` (unarchived)**: **5** phone numbers (10 rows)

## 1. Duplicate `user_id` in `customer` (Triggers `customer_repo.get_by_user_id`)

Active (`archived_at IS NULL`) `customer` rows sharing the same `user_id`:

| Shared `user_id` | Profile `id` | `user_id` | Name | Email | Phone | Created At |
|---|---|---|---|---|---|---|
| `6d8d1cef-3555-40c9-82a2-90c2795b086d` | `e60e86b3-70d5-4918-aa55-729ab111dfd8` | `6d8d1cef-3555-40c9-82a2-90c2795b086d` | Fita Wegene | 251941024355@phone.zemen.app | +251941024355 | 2026-10-08 07:55:12.879547+00:00 |
| `6d8d1cef-3555-40c9-82a2-90c2795b086d` | `ecb8aa83-fe37-4dd9-b0cf-45be90a5c0f2` | `6d8d1cef-3555-40c9-82a2-90c2795b086d` | Fita Wegene | 251941024355@phone.zemen.app | +251941024355 | 2026-12-16 06:16:05.282748+00:00 |
| `93fa5cbe-fe9a-481e-bc41-f16c767bfdaf` | `a52f69e1-8bf1-4bbc-b0ab-013740d4aa05` | `93fa5cbe-fe9a-481e-bc41-f16c767bfdaf` | Melese2 Ayen2 |  | +251943379308 | 2026-11-19 12:22:58.730076+00:00 |
| `93fa5cbe-fe9a-481e-bc41-f16c767bfdaf` | `3dba9180-5a6b-4c1e-8779-1bdab93943a0` | `93fa5cbe-fe9a-481e-bc41-f16c767bfdaf` | Melese Ayen | mele@gmail.com | +251943379308 | 2026-12-13 19:47:22.412861+00:00 |
| `bb0018ab-1b7e-4316-9128-2830a9bb84fb` | `7bbf13de-2069-4e0c-a32d-d72c1d8df6c7` | `bb0018ab-1b7e-4316-9128-2830a9bb84fb` | Temu  Shife | temutemu@gmail.com | +251965587189 | 2026-05-12 21:50:47.986733+00:00 |
| `bb0018ab-1b7e-4316-9128-2830a9bb84fb` | `bb0018ab-1b7e-4316-9128-2830a9bb84fb` | `bb0018ab-1b7e-4316-9128-2830a9bb84fb` | Temu Shife | temutemu63@gmail.com | +251965587189 | 2026-05-12 21:52:25.684970+00:00 |
| `c20530e7-d729-43ed-b71a-ef7d9dd3cdf3` | `2a67f200-14ae-4cdc-9c3e-158f52e16710` | `c20530e7-d729-43ed-b71a-ef7d9dd3cdf3` | Kena Girma |  | +251912323811 | 2026-12-09 13:24:03.030170+00:00 |
| `c20530e7-d729-43ed-b71a-ef7d9dd3cdf3` | `18c610a2-562f-4f2c-9c4a-21865854488a` | `c20530e7-d729-43ed-b71a-ef7d9dd3cdf3` | Kena Girma |  | +251912323811 | 2026-12-16 09:36:40.001852+00:00 |

## 2. Duplicate `user_id` in `provider` (Triggers `provider_repo.get_by_user_id`)

Active (`archived_at IS NULL`) `provider` rows sharing the same `user_id`:

| Shared `user_id` | Profile `id` | `user_id` | Name | Email | Phone | Created At |
|---|---|---|---|---|---|---|
| `0144d906-0e30-44a9-acae-eeb5bac8b21d` | `8a74bbba-e3c6-483e-a91c-be4fec1db326` | `0144d906-0e30-44a9-acae-eeb5bac8b21d` | Kukusha Salo | kukushasallo21@gmail.com | +251961203837 | 2026-05-14 22:32:57.441779+00:00 |
| `0144d906-0e30-44a9-acae-eeb5bac8b21d` | `0144d906-0e30-44a9-acae-eeb5bac8b21d` | `0144d906-0e30-44a9-acae-eeb5bac8b21d` | Abdi Saliya | kukushasalo21@gmail.com | +251961203837 | 2026-05-20 14:25:11.539680+00:00 |
| `0d4bea22-e377-42e3-891b-988050499e76` | `d0df48a7-212e-4749-9f0e-6cea6c8c680d` | `0d4bea22-e377-42e3-891b-988050499e76` | Hana Tamirat | hannah78@gmail.com | +251951175959 | 2026-06-13 09:48:17.671746+00:00 |
| `0d4bea22-e377-42e3-891b-988050499e76` | `0d4bea22-e377-42e3-891b-988050499e76` | `0d4bea22-e377-42e3-891b-988050499e76` | Hana Tame | hanna77@gmail.com | +251951175959 | 2026-06-13 10:00:36.796041+00:00 |
| `11721c19-f3ba-4c24-8262-729806834251` | `75093c6e-31dc-4451-8b1f-d376ec3469b8` | `11721c19-f3ba-4c24-8262-729806834251` | A H | m@g.com | +251948773738 | 2026-05-24 09:32:36.935342+00:00 |
| `11721c19-f3ba-4c24-8262-729806834251` | `11721c19-f3ba-4c24-8262-729806834251` | `11721c19-f3ba-4c24-8262-729806834251` | A H | a@gmail.com | +251948773738 | 2026-05-24 09:46:46.439379+00:00 |
| `20901b70-6087-4215-bf00-d55790ed6992` | `20901b70-6087-4215-bf00-d55790ed6992` | `20901b70-6087-4215-bf00-d55790ed6992` | Tofek Mestofa | tofekmestofa11@gmail.com | +251918266753 | 2026-05-13 18:26:39.913070+00:00 |
| `20901b70-6087-4215-bf00-d55790ed6992` | `3d4b1b61-51c0-4818-9aaa-21366dd2e21b` | `20901b70-6087-4215-bf00-d55790ed6992` | Tofek mestofa | tmestofa7@gmail.com | +251918266753 | 2026-07-04 19:10:14.820146+00:00 |
| `233d015f-df64-446c-ace1-a9ac9bb9cd62` | `ba40cbea-43f7-471e-be8d-2d2eff5981bc` | `233d015f-df64-446c-ace1-a9ac9bb9cd62` | Melese 5 Ayen 5 | ma6@gmail.com | +251943379304 | 2026-06-11 23:12:27.394133+00:00 |
| `233d015f-df64-446c-ace1-a9ac9bb9cd62` | `233d015f-df64-446c-ace1-a9ac9bb9cd62` | `233d015f-df64-446c-ace1-a9ac9bb9cd62` | Melese Ayen | kamobor645@doefy.com | +251943379304 | 2026-07-02 14:43:38.056011+00:00 |
| `2347f811-3f7d-4b81-8b64-0b8f3a9356dc` | `88bce7d1-6954-4636-8885-de7795f7ab2c` | `2347f811-3f7d-4b81-8b64-0b8f3a9356dc` | Biruk Sertsmedhine | birukserts16@gmail.com | +251901016491 | 2026-06-03 21:20:31.571685+00:00 |
| `2347f811-3f7d-4b81-8b64-0b8f3a9356dc` | `2347f811-3f7d-4b81-8b64-0b8f3a9356dc` | `2347f811-3f7d-4b81-8b64-0b8f3a9356dc` | Biruk Sertsmedihn | birukserts166@gmail.com | +251901016491 | 2026-06-03 21:36:29.720471+00:00 |
| `26fe51df-e309-4e5c-82fa-c3c053056d82` | `26fe51df-e309-4e5c-82fa-c3c053056d82` | `26fe51df-e309-4e5c-82fa-c3c053056d82` | Hannah  Tamirat | tamirathanna7@gmail.com | +251978048796 | 2026-05-18 04:42:21.224050+00:00 |
| `26fe51df-e309-4e5c-82fa-c3c053056d82` | `ac05ddd2-2b74-4942-b38a-fe50a230a95e` | `26fe51df-e309-4e5c-82fa-c3c053056d82` | Bereker Nasr | hanna7@gmail.com | +251978048796 | 2026-05-21 14:53:49.248997+00:00 |
| `2d1ca7ba-285a-4907-b320-f9f28fa7ecc0` | `b9fb5dc1-62af-44fb-994d-45dceb2708a4` | `2d1ca7ba-285a-4907-b320-f9f28fa7ecc0` | Tigiset Alemayhu | selamtege3@gmil.com | +251920171457 | 2026-06-07 22:23:05.947551+00:00 |
| `2d1ca7ba-285a-4907-b320-f9f28fa7ecc0` | `2d1ca7ba-285a-4907-b320-f9f28fa7ecc0` | `2d1ca7ba-285a-4907-b320-f9f28fa7ecc0` | Tigist Alemayehu | selamtege3@gmail.com | +251920171457 | 2026-06-07 22:40:25.626007+00:00 |
| `39e94357-1a28-4128-8386-06b47fc29713` | `c8c9906e-dfb3-409c-8290-913e24d9de0c` | `39e94357-1a28-4128-8386-06b47fc29713` | Afomiy Ketema | afomiyaketema3@gmail.com | +251989438998 | 2026-07-02 17:18:52.534323+00:00 |
| `39e94357-1a28-4128-8386-06b47fc29713` | `39e94357-1a28-4128-8386-06b47fc29713` | `39e94357-1a28-4128-8386-06b47fc29713` | Afomiya  Ketema | afomiyaketema7@gmail.com | +251989438998 | 2026-07-03 11:14:11.856018+00:00 |
| `39fda0f9-7fe9-4fed-bab2-afeb59ee2c11` | `990a1db5-4958-47e5-ba95-b87b37b6540f` | `39fda0f9-7fe9-4fed-bab2-afeb59ee2c11` | Abiyu Alebek | abiyualebel@gmail.com | +251950398269 | 2026-05-14 06:20:03.579450+00:00 |
| `39fda0f9-7fe9-4fed-bab2-afeb59ee2c11` | `39fda0f9-7fe9-4fed-bab2-afeb59ee2c11` | `39fda0f9-7fe9-4fed-bab2-afeb59ee2c11` | Abiyu  Alebe | abiyualebel13@gmail.com | +251950398269 | 2026-05-14 06:24:01.342637+00:00 |
| `3f5ee1c9-2f7d-4100-a1b9-a4192f5eab8b` | `3f5ee1c9-2f7d-4100-a1b9-a4192f5eab8b` | `3f5ee1c9-2f7d-4100-a1b9-a4192f5eab8b` | Bantayehu Mandefro | bantayehuman1@gmail.com | +251941513286 | 2026-05-12 19:55:06.917534+00:00 |
| `3f5ee1c9-2f7d-4100-a1b9-a4192f5eab8b` | `8f802ab7-f005-44f9-975e-8dc4f470902c` | `3f5ee1c9-2f7d-4100-a1b9-a4192f5eab8b` | Bantayehu  Mandefro | bantayehuman@gmail.com | +251941513286 | 2026-08-05 07:57:07.894920+00:00 |
| `5010c463-e291-4cc7-b152-b758857f8580` | `d1de64bd-7ea5-413d-8bb5-4242c55fa9f5` | `5010c463-e291-4cc7-b152-b758857f8580` | Meles Ayen | admas.terefe.girma@gmail.com | +251943379300 | 2026-07-02 16:01:24.930054+00:00 |
| `5010c463-e291-4cc7-b152-b758857f8580` | `5010c463-e291-4cc7-b152-b758857f8580` | `5010c463-e291-4cc7-b152-b758857f8580` | Mele Chisolu | meleseayen2018@gmail.com | +251943379300 | 2026-07-15 09:33:53.720868+00:00 |
| `510395d9-aa1d-47b6-8def-f1c0e18639ea` | `8fa9f456-e2d3-49d4-ab4a-f6a153af7664` | `510395d9-aa1d-47b6-8def-f1c0e18639ea` | Mesenbet Tsegaw | meseviva@hotmail.com | +251941226734 | 2026-05-23 15:24:43.845581+00:00 |
| `510395d9-aa1d-47b6-8def-f1c0e18639ea` | `510395d9-aa1d-47b6-8def-f1c0e18639ea` | `510395d9-aa1d-47b6-8def-f1c0e18639ea` | Mesenbet Tsegaw | meseviva@gmail.com | +251941226734 | 2026-06-05 08:25:06.544259+00:00 |
| `7d78da49-3046-4d88-8600-48240b91b32f` | `10e0a174-c2bb-4777-a9bf-cfaffda8d672` | `7d78da49-3046-4d88-8600-48240b91b32f` | SHEGE TECH  PLC | shegetech@gmail.com | +251913273416 | 2026-05-19 12:50:27.480868+00:00 |
| `7d78da49-3046-4d88-8600-48240b91b32f` | `7d78da49-3046-4d88-8600-48240b91b32f` | `7d78da49-3046-4d88-8600-48240b91b32f` | Mebrahten Gebreyohannes | mebrahten2020@gmail.com | +251913273416 | 2026-05-19 12:51:26.168260+00:00 |
| `7fdf9951-2734-43ff-98e0-c4edfb8f246e` | `7fdf9951-2734-43ff-98e0-c4edfb8f246e` | `7fdf9951-2734-43ff-98e0-c4edfb8f246e` | Yesuf A. | yesufanwaryes@gmail.com | +251982264605 | 2026-05-14 22:03:02.524737+00:00 |
| `7fdf9951-2734-43ff-98e0-c4edfb8f246e` | `f36780c2-7a00-4177-9172-9332aca01637` | `7fdf9951-2734-43ff-98e0-c4edfb8f246e` | Masre Mule | masrimule2009@gmail.com | +251982264605 | 2026-08-04 12:00:03.459575+00:00 |
| `a8f7a183-1361-4571-a0cd-57cf4c110847` | `97d687e8-4c2d-41a1-853c-48a2fc783e70` | `a8f7a183-1361-4571-a0cd-57cf4c110847` | Mele Ayu | meleseayen2000@gmail.com | +251943379308 | 2026-07-15 09:42:35.342488+00:00 |
| `a8f7a183-1361-4571-a0cd-57cf4c110847` | `c3d01a7d-c60b-4476-b17e-2f28411ff938` | `a8f7a183-1361-4571-a0cd-57cf4c110847` | Melese Ayen2 | meleseayen2016@gmail.com | +251943379308 | 2026-12-11 10:18:51.905175+00:00 |
| `aa51363d-010c-4c24-bea3-beada098b652` | `f02b57ed-2164-462a-84e5-a89fcd60b22c` | `aa51363d-010c-4c24-bea3-beada098b652` | Yared Hasat | yaredyabu@gmail.com | +251991877785 | 2026-06-03 21:21:11.267578+00:00 |
| `aa51363d-010c-4c24-bea3-beada098b652` | `aa51363d-010c-4c24-bea3-beada098b652` | `aa51363d-010c-4c24-bea3-beada098b652` | Yared  Getnet | yarecyabu@gmail.com | +251991877785 | 2026-06-03 22:06:22.248042+00:00 |
| `ae26bf63-38f0-4ecb-9add-cee0c29c1458` | `167b7eda-b9c7-4e39-9409-5d4bb9f9e2f4` | `ae26bf63-38f0-4ecb-9add-cee0c29c1458` | Liul Kl | hh@gmail.com | +251984691228 | 2026-07-15 12:35:30.723150+00:00 |
| `ae26bf63-38f0-4ecb-9add-cee0c29c1458` | `da3d4d11-afab-473e-ad36-200fc44a6420` | `ae26bf63-38f0-4ecb-9add-cee0c29c1458` | Leul Provider | fffd@gmail.com | +251984691228 | 2026-12-15 10:57:31.217821+00:00 |
| `aefd8d71-4b9f-41de-8491-518ae31b6b9f` | `aefd8d71-4b9f-41de-8491-518ae31b6b9f` | `aefd8d71-4b9f-41de-8491-518ae31b6b9f` | Melese3 Ayen3 | ma3@gmail.com | +251943379301 | 2026-06-11 20:15:45.848819+00:00 |
| `aefd8d71-4b9f-41de-8491-518ae31b6b9f` | `bc4b6845-ad16-4eb5-bc47-7bfff5958845` | `aefd8d71-4b9f-41de-8491-518ae31b6b9f` | Meleseeee Ayennnn | digayic988@asitrai.com | +251943379301 | 2026-07-03 08:23:29.583954+00:00 |
| `cacb7fd8-4d3e-482c-9bf6-831d20d70b73` | `cacb7fd8-4d3e-482c-9bf6-831d20d70b73` | `cacb7fd8-4d3e-482c-9bf6-831d20d70b73` | Henok Mengistu | shalomhenok212@gmail.com | +251974460916 | 2026-05-29 20:04:38.942204+00:00 |
| `cacb7fd8-4d3e-482c-9bf6-831d20d70b73` | `07fb8d2e-bcd8-48c0-b950-424de475acdf` | `cacb7fd8-4d3e-482c-9bf6-831d20d70b73` | Henok Mengistu | henok12mengistu@gmail.com | +251974460916 | 2026-07-31 11:38:55.995506+00:00 |
| `d7725d58-e5f0-400c-9a11-d0e2897476f5` | `02cf5600-4cde-41e6-9d25-ad27d5c9f654` | `d7725d58-e5f0-400c-9a11-d0e2897476f5` | Kidus Embaye | kidusbahta43@gmail.com | +251950271231 | 2026-05-19 12:40:43.511240+00:00 |
| `d7725d58-e5f0-400c-9a11-d0e2897476f5` | `d7725d58-e5f0-400c-9a11-d0e2897476f5` | `d7725d58-e5f0-400c-9a11-d0e2897476f5` | Kidus  Bahta | 251950271231@phone.zemen.app | +251950271231 | 2026-09-26 06:54:35.132269+00:00 |
| `e3d189fd-5d24-4306-a1ad-2eef4101edeb` | `8aea00f1-c424-40d4-88f2-054a689728c1` | `e3d189fd-5d24-4306-a1ad-2eef4101edeb` | Sisay  Abebe | sisay6903@gmail.com | +251966330425 | 2026-05-25 19:11:12.657320+00:00 |
| `e3d189fd-5d24-4306-a1ad-2eef4101edeb` | `e3d189fd-5d24-4306-a1ad-2eef4101edeb` | `e3d189fd-5d24-4306-a1ad-2eef4101edeb` | Kalina Girma | kalinagirma450@gmail.com | +251966330425 | 2026-05-27 18:50:35.731667+00:00 |
| `e7f8b3ae-b43b-4955-8f2e-05e39adf9798` | `9ccc6cae-0bfb-4eab-8d4a-c6e8ebfb1deb` | `e7f8b3ae-b43b-4955-8f2e-05e39adf9798` | Zerihun Getachew | gmakebel1@gmail.com | +251913246073 | 2026-05-18 14:42:04.915321+00:00 |
| `e7f8b3ae-b43b-4955-8f2e-05e39adf9798` | `e7f8b3ae-b43b-4955-8f2e-05e39adf9798` | `e7f8b3ae-b43b-4955-8f2e-05e39adf9798` | Zerihun Getachew | gmakebel@gmail.com | +251913246073 | 2026-08-05 08:25:13.704869+00:00 |

## 3. Duplicate `user_id` in `handyman` (Triggers `handyman_repo.get_by_user_id`)

`handyman` rows sharing the same `user_id`:

| Shared `user_id` | Profile `id` | `user_id` | Name | Email | Phone | Created At |
|---|---|---|---|---|---|---|
| `56dd65f7-c725-4c47-91be-a55b6dfcb709` | `88e51053-1d20-49c9-a832-1c961b37c732` | `56dd65f7-c725-4c47-91be-a55b6dfcb709` | Fozia Kassa | foziakassa7@gmail.com | 927429720 | 2026-06-17 07:56:52.712228+00:00 |
| `56dd65f7-c725-4c47-91be-a55b6dfcb709` | `a925f9ad-d619-47a4-a59a-541e25db2d91` | `56dd65f7-c725-4c47-91be-a55b6dfcb709` | foziaa Kassa | foziakassa04@gmail.com | 927429720 | 2026-06-17 08:30:08.080211+00:00 |

## 4. Duplicate `phoneNumber` in `provider` (Triggers `provider_repo.get_by_phone`)

Active (`archived_at IS NULL`) `provider` rows sharing the same `phoneNumber`:

| Shared `phoneNumber` | Profile `id` | `user_id` | Name | Email | Phone | Created At |
|---|---|---|---|---|---|---|
| `+251901016491` | `88bce7d1-6954-4636-8885-de7795f7ab2c` | `2347f811-3f7d-4b81-8b64-0b8f3a9356dc` | Biruk Sertsmedhine | birukserts16@gmail.com | +251901016491 | 2026-06-03 21:20:31.571685+00:00 |
| `+251901016491` | `2347f811-3f7d-4b81-8b64-0b8f3a9356dc` | `2347f811-3f7d-4b81-8b64-0b8f3a9356dc` | Biruk Sertsmedihn | birukserts166@gmail.com | +251901016491 | 2026-06-03 21:36:29.720471+00:00 |
| `+251913246073` | `9ccc6cae-0bfb-4eab-8d4a-c6e8ebfb1deb` | `e7f8b3ae-b43b-4955-8f2e-05e39adf9798` | Zerihun Getachew | gmakebel1@gmail.com | +251913246073 | 2026-05-18 14:42:04.915321+00:00 |
| `+251913246073` | `e7f8b3ae-b43b-4955-8f2e-05e39adf9798` | `e7f8b3ae-b43b-4955-8f2e-05e39adf9798` | Zerihun Getachew | gmakebel@gmail.com | +251913246073 | 2026-08-05 08:25:13.704869+00:00 |
| `+251913273416` | `10e0a174-c2bb-4777-a9bf-cfaffda8d672` | `7d78da49-3046-4d88-8600-48240b91b32f` | SHEGE TECH  PLC | shegetech@gmail.com | +251913273416 | 2026-05-19 12:50:27.480868+00:00 |
| `+251913273416` | `7d78da49-3046-4d88-8600-48240b91b32f` | `7d78da49-3046-4d88-8600-48240b91b32f` | Mebrahten Gebreyohannes | mebrahten2020@gmail.com | +251913273416 | 2026-05-19 12:51:26.168260+00:00 |
| `+251918266753` | `20901b70-6087-4215-bf00-d55790ed6992` | `20901b70-6087-4215-bf00-d55790ed6992` | Tofek Mestofa | tofekmestofa11@gmail.com | +251918266753 | 2026-05-13 18:26:39.913070+00:00 |
| `+251918266753` | `3d4b1b61-51c0-4818-9aaa-21366dd2e21b` | `20901b70-6087-4215-bf00-d55790ed6992` | Tofek mestofa | tmestofa7@gmail.com | +251918266753 | 2026-07-04 19:10:14.820146+00:00 |
| `+251920171457` | `b9fb5dc1-62af-44fb-994d-45dceb2708a4` | `2d1ca7ba-285a-4907-b320-f9f28fa7ecc0` | Tigiset Alemayhu | selamtege3@gmil.com | +251920171457 | 2026-06-07 22:23:05.947551+00:00 |
| `+251920171457` | `2d1ca7ba-285a-4907-b320-f9f28fa7ecc0` | `2d1ca7ba-285a-4907-b320-f9f28fa7ecc0` | Tigist Alemayehu | selamtege3@gmail.com | +251920171457 | 2026-06-07 22:40:25.626007+00:00 |
| `+251941226734` | `8fa9f456-e2d3-49d4-ab4a-f6a153af7664` | `510395d9-aa1d-47b6-8def-f1c0e18639ea` | Mesenbet Tsegaw | meseviva@hotmail.com | +251941226734 | 2026-05-23 15:24:43.845581+00:00 |
| `+251941226734` | `510395d9-aa1d-47b6-8def-f1c0e18639ea` | `510395d9-aa1d-47b6-8def-f1c0e18639ea` | Mesenbet Tsegaw | meseviva@gmail.com | +251941226734 | 2026-06-05 08:25:06.544259+00:00 |
| `+251941513286` | `3f5ee1c9-2f7d-4100-a1b9-a4192f5eab8b` | `3f5ee1c9-2f7d-4100-a1b9-a4192f5eab8b` | Bantayehu Mandefro | bantayehuman1@gmail.com | +251941513286 | 2026-05-12 19:55:06.917534+00:00 |
| `+251941513286` | `8f802ab7-f005-44f9-975e-8dc4f470902c` | `3f5ee1c9-2f7d-4100-a1b9-a4192f5eab8b` | Bantayehu  Mandefro | bantayehuman@gmail.com | +251941513286 | 2026-08-05 07:57:07.894920+00:00 |
| `+251943379300` | `d1de64bd-7ea5-413d-8bb5-4242c55fa9f5` | `5010c463-e291-4cc7-b152-b758857f8580` | Meles Ayen | admas.terefe.girma@gmail.com | +251943379300 | 2026-07-02 16:01:24.930054+00:00 |
| `+251943379300` | `5010c463-e291-4cc7-b152-b758857f8580` | `5010c463-e291-4cc7-b152-b758857f8580` | Mele Chisolu | meleseayen2018@gmail.com | +251943379300 | 2026-07-15 09:33:53.720868+00:00 |
| `+251943379301` | `aefd8d71-4b9f-41de-8491-518ae31b6b9f` | `aefd8d71-4b9f-41de-8491-518ae31b6b9f` | Melese3 Ayen3 | ma3@gmail.com | +251943379301 | 2026-06-11 20:15:45.848819+00:00 |
| `+251943379301` | `bc4b6845-ad16-4eb5-bc47-7bfff5958845` | `aefd8d71-4b9f-41de-8491-518ae31b6b9f` | Meleseeee Ayennnn | digayic988@asitrai.com | +251943379301 | 2026-07-03 08:23:29.583954+00:00 |
| `+251943379304` | `ba40cbea-43f7-471e-be8d-2d2eff5981bc` | `233d015f-df64-446c-ace1-a9ac9bb9cd62` | Melese 5 Ayen 5 | ma6@gmail.com | +251943379304 | 2026-06-11 23:12:27.394133+00:00 |
| `+251943379304` | `233d015f-df64-446c-ace1-a9ac9bb9cd62` | `233d015f-df64-446c-ace1-a9ac9bb9cd62` | Melese Ayen | kamobor645@doefy.com | +251943379304 | 2026-07-02 14:43:38.056011+00:00 |
| `+251943379308` | `97d687e8-4c2d-41a1-853c-48a2fc783e70` | `a8f7a183-1361-4571-a0cd-57cf4c110847` | Mele Ayu | meleseayen2000@gmail.com | +251943379308 | 2026-07-15 09:42:35.342488+00:00 |
| `+251943379308` | `c3d01a7d-c60b-4476-b17e-2f28411ff938` | `a8f7a183-1361-4571-a0cd-57cf4c110847` | Melese Ayen2 | meleseayen2016@gmail.com | +251943379308 | 2026-12-11 10:18:51.905175+00:00 |
| `+251948773738` | `75093c6e-31dc-4451-8b1f-d376ec3469b8` | `11721c19-f3ba-4c24-8262-729806834251` | A H | m@g.com | +251948773738 | 2026-05-24 09:32:36.935342+00:00 |
| `+251948773738` | `11721c19-f3ba-4c24-8262-729806834251` | `11721c19-f3ba-4c24-8262-729806834251` | A H | a@gmail.com | +251948773738 | 2026-05-24 09:46:46.439379+00:00 |
| `+251950271231` | `02cf5600-4cde-41e6-9d25-ad27d5c9f654` | `d7725d58-e5f0-400c-9a11-d0e2897476f5` | Kidus Embaye | kidusbahta43@gmail.com | +251950271231 | 2026-05-19 12:40:43.511240+00:00 |
| `+251950271231` | `d7725d58-e5f0-400c-9a11-d0e2897476f5` | `d7725d58-e5f0-400c-9a11-d0e2897476f5` | Kidus  Bahta | 251950271231@phone.zemen.app | +251950271231 | 2026-09-26 06:54:35.132269+00:00 |
| `+251950398269` | `990a1db5-4958-47e5-ba95-b87b37b6540f` | `39fda0f9-7fe9-4fed-bab2-afeb59ee2c11` | Abiyu Alebek | abiyualebel@gmail.com | +251950398269 | 2026-05-14 06:20:03.579450+00:00 |
| `+251950398269` | `39fda0f9-7fe9-4fed-bab2-afeb59ee2c11` | `39fda0f9-7fe9-4fed-bab2-afeb59ee2c11` | Abiyu  Alebe | abiyualebel13@gmail.com | +251950398269 | 2026-05-14 06:24:01.342637+00:00 |
| `+251951175959` | `d0df48a7-212e-4749-9f0e-6cea6c8c680d` | `0d4bea22-e377-42e3-891b-988050499e76` | Hana Tamirat | hannah78@gmail.com | +251951175959 | 2026-06-13 09:48:17.671746+00:00 |
| `+251951175959` | `0d4bea22-e377-42e3-891b-988050499e76` | `0d4bea22-e377-42e3-891b-988050499e76` | Hana Tame | hanna77@gmail.com | +251951175959 | 2026-06-13 10:00:36.796041+00:00 |
| `+251961203837` | `8a74bbba-e3c6-483e-a91c-be4fec1db326` | `0144d906-0e30-44a9-acae-eeb5bac8b21d` | Kukusha Salo | kukushasallo21@gmail.com | +251961203837 | 2026-05-14 22:32:57.441779+00:00 |
| `+251961203837` | `0144d906-0e30-44a9-acae-eeb5bac8b21d` | `0144d906-0e30-44a9-acae-eeb5bac8b21d` | Abdi Saliya | kukushasalo21@gmail.com | +251961203837 | 2026-05-20 14:25:11.539680+00:00 |
| `+251966330425` | `8aea00f1-c424-40d4-88f2-054a689728c1` | `e3d189fd-5d24-4306-a1ad-2eef4101edeb` | Sisay  Abebe | sisay6903@gmail.com | +251966330425 | 2026-05-25 19:11:12.657320+00:00 |
| `+251966330425` | `e3d189fd-5d24-4306-a1ad-2eef4101edeb` | `e3d189fd-5d24-4306-a1ad-2eef4101edeb` | Kalina Girma | kalinagirma450@gmail.com | +251966330425 | 2026-05-27 18:50:35.731667+00:00 |
| `+251974460916` | `cacb7fd8-4d3e-482c-9bf6-831d20d70b73` | `cacb7fd8-4d3e-482c-9bf6-831d20d70b73` | Henok Mengistu | shalomhenok212@gmail.com | +251974460916 | 2026-05-29 20:04:38.942204+00:00 |
| `+251974460916` | `07fb8d2e-bcd8-48c0-b950-424de475acdf` | `cacb7fd8-4d3e-482c-9bf6-831d20d70b73` | Henok Mengistu | henok12mengistu@gmail.com | +251974460916 | 2026-07-31 11:38:55.995506+00:00 |
| `+251978048796` | `26fe51df-e309-4e5c-82fa-c3c053056d82` | `26fe51df-e309-4e5c-82fa-c3c053056d82` | Hannah  Tamirat | tamirathanna7@gmail.com | +251978048796 | 2026-05-18 04:42:21.224050+00:00 |
| `+251978048796` | `ac05ddd2-2b74-4942-b38a-fe50a230a95e` | `26fe51df-e309-4e5c-82fa-c3c053056d82` | Bereker Nasr | hanna7@gmail.com | +251978048796 | 2026-05-21 14:53:49.248997+00:00 |
| `+251982264605` | `7fdf9951-2734-43ff-98e0-c4edfb8f246e` | `7fdf9951-2734-43ff-98e0-c4edfb8f246e` | Yesuf A. | yesufanwaryes@gmail.com | +251982264605 | 2026-05-14 22:03:02.524737+00:00 |
| `+251982264605` | `f36780c2-7a00-4177-9172-9332aca01637` | `7fdf9951-2734-43ff-98e0-c4edfb8f246e` | Masre Mule | masrimule2009@gmail.com | +251982264605 | 2026-08-04 12:00:03.459575+00:00 |
| `+251984691228` | `167b7eda-b9c7-4e39-9409-5d4bb9f9e2f4` | `ae26bf63-38f0-4ecb-9add-cee0c29c1458` | Liul Kl | hh@gmail.com | +251984691228 | 2026-07-15 12:35:30.723150+00:00 |
| `+251984691228` | `da3d4d11-afab-473e-ad36-200fc44a6420` | `ae26bf63-38f0-4ecb-9add-cee0c29c1458` | Leul Provider | fffd@gmail.com | +251984691228 | 2026-12-15 10:57:31.217821+00:00 |
| `+251989438998` | `c8c9906e-dfb3-409c-8290-913e24d9de0c` | `39e94357-1a28-4128-8386-06b47fc29713` | Afomiy Ketema | afomiyaketema3@gmail.com | +251989438998 | 2026-07-02 17:18:52.534323+00:00 |
| `+251989438998` | `39e94357-1a28-4128-8386-06b47fc29713` | `39e94357-1a28-4128-8386-06b47fc29713` | Afomiya  Ketema | afomiyaketema7@gmail.com | +251989438998 | 2026-07-03 11:14:11.856018+00:00 |
| `+251991732568` | `57b09edd-2524-4b4d-a2ac-699c348a6e07` | `57b09edd-2524-4b4d-a2ac-699c348a6e07` | Gah Sys | yjy@gmail.com | +251991732568 | 2026-11-19 08:21:59.849523+00:00 |
| `+251991732568` | `b88e9e66-b7b5-46f9-af5d-34dd16be02da` | `2e5cad31-f660-4e62-a39b-8fffc7f8c975` | string string | test@gmail.com | +251991732568 | 2026-11-30 13:10:27.373886+00:00 |
| `+251991877785` | `f02b57ed-2164-462a-84e5-a89fcd60b22c` | `aa51363d-010c-4c24-bea3-beada098b652` | Yared Hasat | yaredyabu@gmail.com | +251991877785 | 2026-06-03 21:21:11.267578+00:00 |
| `+251991877785` | `aa51363d-010c-4c24-bea3-beada098b652` | `aa51363d-010c-4c24-bea3-beada098b652` | Yared  Getnet | yarecyabu@gmail.com | +251991877785 | 2026-06-03 22:06:22.248042+00:00 |

## 5. Duplicate `phoneNumber` in `handyman` (Triggers `handyman_repo.get_by_phone`)

`handyman` rows sharing the same `phoneNumber`:

| Shared `phoneNumber` | Profile `id` | `user_id` | Name | Email | Phone | Created At |
|---|---|---|---|---|---|---|
| `927429720` | `88e51053-1d20-49c9-a832-1c961b37c732` | `56dd65f7-c725-4c47-91be-a55b6dfcb709` | Fozia Kassa | foziakassa7@gmail.com | 927429720 | 2026-06-17 07:56:52.712228+00:00 |
| `927429720` | `a925f9ad-d619-47a4-a59a-541e25db2d91` | `56dd65f7-c725-4c47-91be-a55b6dfcb709` | foziaa Kassa | foziakassa04@gmail.com | 927429720 | 2026-06-17 08:30:08.080211+00:00 |

## 6. Duplicate `phone` in `customer`

Active (`archived_at IS NULL`) `customer` rows sharing the same `phone` (`customer_repo.get_by_phone` uses `.first()`, listed here for completeness):

| Shared `phone` | Profile `id` | `user_id` | Name | Email | Phone | Created At |
|---|---|---|---|---|---|---|
| `+251725087692` | `8a8f7b79-d371-4a7e-b140-162da35cc5cc` | `79878b34-5add-48e9-a543-d4cd11000d4c` | Fozia Kassa | foziakassa07@gmail.com | +251725087692 | 2026-06-17 10:30:14.648496+00:00 |
| `+251725087692` | `6d69d556-6730-4840-bbc5-af06bf180ce2` | `eb9d45f4-ea06-4d1f-8e73-84f13e265220` | Fozia Kasssasnnxn |  | +251725087692 | 2026-12-16 07:32:05.366762+00:00 |
| `+251912323811` | `2a67f200-14ae-4cdc-9c3e-158f52e16710` | `c20530e7-d729-43ed-b71a-ef7d9dd3cdf3` | Kena Girma |  | +251912323811 | 2026-12-09 13:24:03.030170+00:00 |
| `+251912323811` | `18c610a2-562f-4f2c-9c4a-21865854488a` | `c20530e7-d729-43ed-b71a-ef7d9dd3cdf3` | Kena Girma |  | +251912323811 | 2026-12-16 09:36:40.001852+00:00 |
| `+251941024355` | `e60e86b3-70d5-4918-aa55-729ab111dfd8` | `6d8d1cef-3555-40c9-82a2-90c2795b086d` | Fita Wegene | 251941024355@phone.zemen.app | +251941024355 | 2026-10-08 07:55:12.879547+00:00 |
| `+251941024355` | `ecb8aa83-fe37-4dd9-b0cf-45be90a5c0f2` | `6d8d1cef-3555-40c9-82a2-90c2795b086d` | Fita Wegene | 251941024355@phone.zemen.app | +251941024355 | 2026-12-16 06:16:05.282748+00:00 |
| `+251943379308` | `a52f69e1-8bf1-4bbc-b0ab-013740d4aa05` | `93fa5cbe-fe9a-481e-bc41-f16c767bfdaf` | Melese2 Ayen2 |  | +251943379308 | 2026-11-19 12:22:58.730076+00:00 |
| `+251943379308` | `3dba9180-5a6b-4c1e-8779-1bdab93943a0` | `93fa5cbe-fe9a-481e-bc41-f16c767bfdaf` | Melese Ayen | mele@gmail.com | +251943379308 | 2026-12-13 19:47:22.412861+00:00 |
| `+251965587189` | `7bbf13de-2069-4e0c-a32d-d72c1d8df6c7` | `bb0018ab-1b7e-4316-9128-2830a9bb84fb` | Temu  Shife | temutemu@gmail.com | +251965587189 | 2026-05-12 21:50:47.986733+00:00 |
| `+251965587189` | `bb0018ab-1b7e-4316-9128-2830a9bb84fb` | `bb0018ab-1b7e-4316-9128-2830a9bb84fb` | Temu Shife | temutemu63@gmail.com | +251965587189 | 2026-05-12 21:52:25.684970+00:00 |
