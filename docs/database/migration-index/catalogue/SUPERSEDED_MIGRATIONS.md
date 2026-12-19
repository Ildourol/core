# Superseded migrations and override edges

> **Generated document.** Read-only audit from the canonical lineage/override artifacts. Do not edit by hand; regenerate with `mi.py docs generate`. Overwritten values are not proof of safe deletion; consolidation/editing still requires V2 eligibility, verification and owner approval.

[Catalogue](MIGRATION_CATALOGUE.md) · [Catalogue index](README.md) · [Migration history](MIGRATION_HISTORY.md)

## Full and partial supersession summary

Full supersession: 3 migration(s); partial supersession: 332 migration(s). Classification compares distinct earlier lineage entry IDs referenced by override edges with indexed lineage entry counts; it describes static override coverage, not safe deletion or live DB state.

| Migration | Stream / order | Status | Lineage entries | Superseded entries | Remaining effective fixes | Dependency edges | Report |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 20221108221837\_world | world #266 | fully superseded | 6 | 6 | 0 | 28 | [report](by-migration/20221108221837_world.md#supersession) |
| 20230104122509\_world | world #286 | fully superseded | 2 | 2 | 0 | 13 | [report](by-migration/20230104122509_world.md#supersession) |
| 20250321173801\_world | world #853 | fully superseded | 2 | 2 | 0 | 17 | [report](by-migration/20250321173801_world.md#supersession) |
| 20210515110157\_world | world #1 | partially superseded | 6626 | 520 | 6106 | 1566 | [report](by-migration/20210515110157_world.md#supersession) |
| 20210619111607\_world | world #4 | partially superseded | 1969 | 39 | 1930 | 112 | [report](by-migration/20210619111607_world.md#supersession) |
| 20210619173040\_world | world #5 | partially superseded | 8394 | 17 | 8377 | 438 | [report](by-migration/20210619173040_world.md#supersession) |
| 20210621131153\_world | world #8 | partially superseded | 120 | 15 | 105 | 55 | [report](by-migration/20210621131153_world.md#supersession) |
| 20210621132626\_world | world #9 | partially superseded | 1189 | 47 | 1142 | 177 | [report](by-migration/20210621132626_world.md#supersession) |
| 20210623174520\_world | world #10 | partially superseded | 1726 | 4 | 1722 | 690 | [report](by-migration/20210623174520_world.md#supersession) |
| 20210624194440\_world | world #12 | partially superseded | 3905 | 518 | 3387 | 17671 | [report](by-migration/20210624194440_world.md#supersession) |
| 20210628233951\_world | world #13 | partially superseded | 350 | 71 | 279 | 78 | [report](by-migration/20210628233951_world.md#supersession) |
| 20210703120537\_world | world #15 | partially superseded | 3089 | 43 | 3046 | 1654 | [report](by-migration/20210703120537_world.md#supersession) |
| 20210712122654\_world | world #18 | partially superseded | 133 | 36 | 97 | 79 | [report](by-migration/20210712122654_world.md#supersession) |
| 20210712143257\_world | world #19 | partially superseded | 501 | 15 | 486 | 162 | [report](by-migration/20210712143257_world.md#supersession) |
| 20210717112243\_world | world #21 | partially superseded | 28 | 14 | 14 | 12 | [report](by-migration/20210717112243_world.md#supersession) |
| 20210717172913\_world | world #22 | partially superseded | 803 | 3 | 800 | 350 | [report](by-migration/20210717172913_world.md#supersession) |
| 20210718075814\_world | world #23 | partially superseded | 12553 | 123 | 12430 | 1219 | [report](by-migration/20210718075814_world.md#supersession) |
| 20210724110239\_world | world #25 | partially superseded | 1709 | 93 | 1616 | 372 | [report](by-migration/20210724110239_world.md#supersession) |
| 20210727201033\_world | world #27 | partially superseded | 1589 | 18 | 1571 | 762 | [report](by-migration/20210727201033_world.md#supersession) |
| 20210728135018\_world | world #29 | partially superseded | 1049 | 12 | 1037 | 32 | [report](by-migration/20210728135018_world.md#supersession) |
| 20210731083000\_world | world #31 | partially superseded | 591 | 75 | 516 | 260 | [report](by-migration/20210731083000_world.md#supersession) |
| 20210731105804\_world | world #32 | partially superseded | 200 | 2 | 198 | 429 | [report](by-migration/20210731105804_world.md#supersession) |
| 20210805151355\_world | world #35 | partially superseded | 14868 | 2023 | 12845 | 2028 | [report](by-migration/20210805151355_world.md#supersession) |
| 20210810191400\_world | world #36 | partially superseded | 15775 | 472 | 15303 | 1802 | [report](by-migration/20210810191400_world.md#supersession) |
| 20210917103954\_world | world #48 | partially superseded | 57 | 14 | 43 | 38 | [report](by-migration/20210917103954_world.md#supersession) |
| 20210924124944\_world | world #50 | partially superseded | 243 | 51 | 192 | 53 | [report](by-migration/20210924124944_world.md#supersession) |
| 20210926210111\_world | world #51 | partially superseded | 315 | 87 | 228 | 121 | [report](by-migration/20210926210111_world.md#supersession) |
| 20211001123303\_world | world #56 | partially superseded | 60 | 36 | 24 | 79 | [report](by-migration/20211001123303_world.md#supersession) |
| 20211007225124\_world | world #57 | partially superseded | 325 | 5 | 320 | 1590 | [report](by-migration/20211007225124_world.md#supersession) |
| 20211121202813\_world | world #68 | partially superseded | 183 | 63 | 120 | 65 | [report](by-migration/20211121202813_world.md#supersession) |
| 20211130234932\_world | world #75 | partially superseded | 343 | 1 | 342 | 90 | [report](by-migration/20211130234932_world.md#supersession) |
| 20211205120352\_world | world #98 | partially superseded | 166 | 7 | 159 | 196 | [report](by-migration/20211205120352_world.md#supersession) |
| 20211210213106\_world | world #106 | partially superseded | 58 | 36 | 22 | 38 | [report](by-migration/20211210213106_world.md#supersession) |
| 20211215111415\_world | world #109 | partially superseded | 8340 | 187 | 8153 | 871 | [report](by-migration/20211215111415_world.md#supersession) |
| 20211221002727\_world | world #114 | partially superseded | 6 | 2 | 4 | 13 | [report](by-migration/20211221002727_world.md#supersession) |
| 20220107120001\_world | world #126 | partially superseded | 2476 | 442 | 2034 | 867 | [report](by-migration/20220107120001_world.md#supersession) |
| 20220116070008\_world | world #131 | partially superseded | 26 | 8 | 18 | 23 | [report](by-migration/20220116070008_world.md#supersession) |
| 20220224185216\_world | world #135 | partially superseded | 20180 | 779 | 19401 | 9097 | [report](by-migration/20220224185216_world.md#supersession) |
| 20220224200448\_world | world #136 | partially superseded | 1461 | 436 | 1025 | 2124 | [report](by-migration/20220224200448_world.md#supersession) |
| 20220311145423\_world | world #137 | partially superseded | 350 | 1 | 349 | 83044 | [report](by-migration/20220311145423_world.md#supersession) |
| 20220315192839\_world | world #138 | partially superseded | 59 | 2 | 57 | 9 | [report](by-migration/20220315192839_world.md#supersession) |
| 20220319115102\_world | world #141 | partially superseded | 585 | 1 | 584 | 829 | [report](by-migration/20220319115102_world.md#supersession) |
| 20220430111613\_world | world #152 | partially superseded | 2473 | 22 | 2451 | 1000 | [report](by-migration/20220430111613_world.md#supersession) |
| 20220501213609\_world | world #153 | partially superseded | 30635 | 5955 | 24680 | 4181 | [report](by-migration/20220501213609_world.md#supersession) |
| 20220610151831\_world | world #164 | partially superseded | 39470 | 618 | 38852 | 175461 | [report](by-migration/20220610151831_world.md#supersession) |
| 20220610205651\_world | world #165 | partially superseded | 20 | 2 | 18 | 15 | [report](by-migration/20220610205651_world.md#supersession) |
| 20220624163458\_world | world #170 | partially superseded | 474 | 232 | 242 | 118 | [report](by-migration/20220624163458_world.md#supersession) |
| 20220717202109\_world | world #180 | partially superseded | 125 | 1 | 124 | 85 | [report](by-migration/20220717202109_world.md#supersession) |
| 20220805072330\_world | world #190 | partially superseded | 14040 | 296 | 13744 | 21794 | [report](by-migration/20220805072330_world.md#supersession) |
| 20220812141955\_world | world #191 | partially superseded | 10 | 1 | 9 | 11 | [report](by-migration/20220812141955_world.md#supersession) |
| 20220821194406\_world | world #198 | partially superseded | 1819 | 101 | 1718 | 1352 | [report](by-migration/20220821194406_world.md#supersession) |
| 20220821213227\_world | world #199 | partially superseded | 2285 | 115 | 2170 | 3314 | [report](by-migration/20220821213227_world.md#supersession) |
| 20220821214504\_world | world #200 | partially superseded | 6479 | 334 | 6145 | 2610 | [report](by-migration/20220821214504_world.md#supersession) |
| 20220826104820\_world | world #207 | partially superseded | 14 | 13 | 1 | 33 | [report](by-migration/20220826104820_world.md#supersession) |
| 20220826172845\_world | world #208 | partially superseded | 346 | 34 | 312 | 1930 | [report](by-migration/20220826172845_world.md#supersession) |
| 20220829174011\_world | world #212 | partially superseded | 1221 | 216 | 1005 | 1158 | [report](by-migration/20220829174011_world.md#supersession) |
| 20220902160533\_world | world #214 | partially superseded | 1218 | 53 | 1165 | 1629 | [report](by-migration/20220902160533_world.md#supersession) |
| 20220904122334\_world | world #216 | partially superseded | 231 | 9 | 222 | 36 | [report](by-migration/20220904122334_world.md#supersession) |
| 20220917141705\_world | world #236 | partially superseded | 4153 | 389 | 3764 | 15611 | [report](by-migration/20220917141705_world.md#supersession) |
| 20220918154102\_world | world #238 | partially superseded | 677 | 34 | 643 | 3471 | [report](by-migration/20220918154102_world.md#supersession) |
| 20221007150643\_world | world #247 | partially superseded | 4918 | 1 | 4917 | 473 | [report](by-migration/20221007150643_world.md#supersession) |
| 20221101120333\_world | world #260 | partially superseded | 462 | 180 | 282 | 139 | [report](by-migration/20221101120333_world.md#supersession) |
| 20221106005233\_world | world #263 | partially superseded | 136 | 17 | 119 | 143 | [report](by-migration/20221106005233_world.md#supersession) |
| 20221107183131\_world | world #264 | partially superseded | 1090 | 1 | 1089 | 1465 | [report](by-migration/20221107183131_world.md#supersession) |
| 20221117074037\_world | world #269 | partially superseded | 5 | 1 | 4 | 91 | [report](by-migration/20221117074037_world.md#supersession) |
| 20221127232342\_world | world #270 | partially superseded | 1691 | 120 | 1571 | 563 | [report](by-migration/20221127232342_world.md#supersession) |
| 20221216203924\_world | world #277 | partially superseded | 43 | 8 | 35 | 155 | [report](by-migration/20221216203924_world.md#supersession) |
| 20230118140947\_world | world #293 | partially superseded | 2678 | 320 | 2358 | 17656 | [report](by-migration/20230118140947_world.md#supersession) |
| 20230118142203\_world | world #294 | partially superseded | 4488 | 2886 | 1602 | 20951 | [report](by-migration/20230118142203_world.md#supersession) |
| 20230125042234\_world | world #297 | partially superseded | 26480 | 130 | 26350 | 37224 | [report](by-migration/20230125042234_world.md#supersession) |
| 20230126005801\_world | world #299 | partially superseded | 159 | 144 | 15 | 369 | [report](by-migration/20230126005801_world.md#supersession) |
| 20230308021711\_world | world #315 | partially superseded | 6907 | 4 | 6903 | 8889 | [report](by-migration/20230308021711_world.md#supersession) |
| 20230314125943\_world | world #321 | partially superseded | 8027 | 50 | 7977 | 9548 | [report](by-migration/20230314125943_world.md#supersession) |
| 20230316080310\_world | world #323 | partially superseded | 443 | 32 | 411 | 494 | [report](by-migration/20230316080310_world.md#supersession) |
| 20230317123807\_world | world #324 | partially superseded | 44 | 5 | 39 | 158 | [report](by-migration/20230317123807_world.md#supersession) |
| 20230317162803\_world | world #326 | partially superseded | 5233 | 753 | 4480 | 1336 | [report](by-migration/20230317162803_world.md#supersession) |
| 20230318055341\_world | world #327 | partially superseded | 12933 | 9156 | 3777 | 9164 | [report](by-migration/20230318055341_world.md#supersession) |
| 20230318090639\_world | world #328 | partially superseded | 383 | 11 | 372 | 374 | [report](by-migration/20230318090639_world.md#supersession) |
| 20230319062327\_world | world #329 | partially superseded | 9022 | 4548 | 4474 | 22945 | [report](by-migration/20230319062327_world.md#supersession) |
| 20230323150538\_world | world #337 | partially superseded | 20 | 2 | 18 | 15 | [report](by-migration/20230323150538_world.md#supersession) |
| 20230325122106\_world | world #340 | partially superseded | 7683 | 1 | 7682 | 13493 | [report](by-migration/20230325122106_world.md#supersession) |
| 20230326192729\_world | world #342 | partially superseded | 41 | 5 | 36 | 157 | [report](by-migration/20230326192729_world.md#supersession) |
| 20230401162635\_world | world #345 | partially superseded | 5185 | 81 | 5104 | 2723 | [report](by-migration/20230401162635_world.md#supersession) |
| 20230409184557\_world | world #349 | partially superseded | 5049 | 132 | 4917 | 9930 | [report](by-migration/20230409184557_world.md#supersession) |
| 20230426074021\_world | world #356 | partially superseded | 1499 | 605 | 894 | 1784 | [report](by-migration/20230426074021_world.md#supersession) |
| 20230428142729\_world | world #357 | partially superseded | 9509 | 76 | 9433 | 8961 | [report](by-migration/20230428142729_world.md#supersession) |
| 20230509115900\_world | world #361 | partially superseded | 7385 | 22 | 7363 | 1271 | [report](by-migration/20230509115900_world.md#supersession) |
| 20230525175252\_world | world #362 | partially superseded | 142 | 4 | 138 | 286 | [report](by-migration/20230525175252_world.md#supersession) |
| 20230603165413\_world | world #366 | partially superseded | 265 | 19 | 246 | 247 | [report](by-migration/20230603165413_world.md#supersession) |
| 20230604080427\_world | world #368 | partially superseded | 127 | 8 | 119 | 32 | [report](by-migration/20230604080427_world.md#supersession) |
| 20230604125023\_world | world #369 | partially superseded | 1092 | 52 | 1040 | 492 | [report](by-migration/20230604125023_world.md#supersession) |
| 20230604173347\_world | world #370 | partially superseded | 1383 | 114 | 1269 | 479 | [report](by-migration/20230604173347_world.md#supersession) |
| 20230604191452\_world | world #371 | partially superseded | 224 | 20 | 204 | 115 | [report](by-migration/20230604191452_world.md#supersession) |
| 20230608162700\_world | world #372 | partially superseded | 31 | 2 | 29 | 49 | [report](by-migration/20230608162700_world.md#supersession) |
| 20230610085513\_world | world #374 | partially superseded | 1046 | 85 | 961 | 437 | [report](by-migration/20230610085513_world.md#supersession) |
| 20230610133401\_world | world #376 | partially superseded | 662 | 5 | 657 | 305 | [report](by-migration/20230610133401_world.md#supersession) |
| 20230610152626\_world | world #377 | partially superseded | 499 | 10 | 489 | 259 | [report](by-migration/20230610152626_world.md#supersession) |
| 20230611095444\_world | world #379 | partially superseded | 1064 | 4 | 1060 | 323 | [report](by-migration/20230611095444_world.md#supersession) |
| 20230611095646\_world | world #380 | partially superseded | 366 | 24 | 342 | 202 | [report](by-migration/20230611095646_world.md#supersession) |
| 20230611150606\_world | world #383 | partially superseded | 1006 | 35 | 971 | 697 | [report](by-migration/20230611150606_world.md#supersession) |
| 20230613170218\_world | world #385 | partially superseded | 1496 | 2 | 1494 | 1113 | [report](by-migration/20230613170218_world.md#supersession) |
| 20230614232809\_world | world #386 | partially superseded | 290 | 7 | 283 | 339 | [report](by-migration/20230614232809_world.md#supersession) |
| 20230616201152\_world | world #388 | partially superseded | 583 | 7 | 576 | 421 | [report](by-migration/20230616201152_world.md#supersession) |
| 20230616205729\_world | world #389 | partially superseded | 800 | 2 | 798 | 411 | [report](by-migration/20230616205729_world.md#supersession) |
| 20230616205930\_world | world #390 | partially superseded | 1194 | 149 | 1045 | 569 | [report](by-migration/20230616205930_world.md#supersession) |
| 20230617052347\_world | world #392 | partially superseded | 961 | 105 | 856 | 513 | [report](by-migration/20230617052347_world.md#supersession) |
| 20230617102111\_world | world #395 | partially superseded | 1278 | 323 | 955 | 772 | [report](by-migration/20230617102111_world.md#supersession) |
| 20230617102255\_world | world #396 | partially superseded | 928 | 2 | 926 | 403 | [report](by-migration/20230617102255_world.md#supersession) |
| 20230617102432\_world | world #397 | partially superseded | 879 | 1 | 878 | 296 | [report](by-migration/20230617102432_world.md#supersession) |
| 20230617102608\_world | world #398 | partially superseded | 893 | 23 | 870 | 351 | [report](by-migration/20230617102608_world.md#supersession) |
| 20230618081042\_world | world #400 | partially superseded | 448 | 46 | 402 | 223 | [report](by-migration/20230618081042_world.md#supersession) |
| 20230620161859\_world | world #405 | partially superseded | 1721 | 89 | 1632 | 867 | [report](by-migration/20230620161859_world.md#supersession) |
| 20230623142542\_world | world #407 | partially superseded | 1076 | 682 | 394 | 712 | [report](by-migration/20230623142542_world.md#supersession) |
| 20230623143144\_world | world #408 | partially superseded | 203 | 4 | 199 | 330 | [report](by-migration/20230623143144_world.md#supersession) |
| 20230625113607\_world | world #409 | partially superseded | 185 | 23 | 162 | 109 | [report](by-migration/20230625113607_world.md#supersession) |
| 20230625113756\_world | world #410 | partially superseded | 121 | 2 | 119 | 74 | [report](by-migration/20230625113756_world.md#supersession) |
| 20230625113954\_world | world #411 | partially superseded | 75 | 1 | 74 | 82 | [report](by-migration/20230625113954_world.md#supersession) |
| 20230625114125\_world | world #412 | partially superseded | 224 | 30 | 194 | 153 | [report](by-migration/20230625114125_world.md#supersession) |
| 20230625114319\_world | world #413 | partially superseded | 450 | 65 | 385 | 191 | [report](by-migration/20230625114319_world.md#supersession) |
| 20230625170942\_world | world #414 | partially superseded | 86 | 13 | 73 | 94 | [report](by-migration/20230625170942_world.md#supersession) |
| 20230625171130\_world | world #415 | partially superseded | 152 | 22 | 130 | 105 | [report](by-migration/20230625171130_world.md#supersession) |
| 20230625171757\_world | world #416 | partially superseded | 89 | 5 | 84 | 34 | [report](by-migration/20230625171757_world.md#supersession) |
| 20230625190524\_world | world #417 | partially superseded | 112 | 13 | 99 | 98 | [report](by-migration/20230625190524_world.md#supersession) |
| 20230626135702\_world | world #420 | partially superseded | 164 | 35 | 129 | 188 | [report](by-migration/20230626135702_world.md#supersession) |
| 20230626160803\_world | world #421 | partially superseded | 248 | 32 | 216 | 108 | [report](by-migration/20230626160803_world.md#supersession) |
| 20230627054342\_world | world #422 | partially superseded | 252 | 72 | 180 | 157 | [report](by-migration/20230627054342_world.md#supersession) |
| 20230627054740\_world | world #424 | partially superseded | 184 | 8 | 176 | 92 | [report](by-migration/20230627054740_world.md#supersession) |
| 20230627153714\_world | world #426 | partially superseded | 105 | 8 | 97 | 99 | [report](by-migration/20230627153714_world.md#supersession) |
| 20230627153910\_world | world #427 | partially superseded | 161 | 12 | 149 | 606 | [report](by-migration/20230627153910_world.md#supersession) |
| 20230629155159\_world | world #434 | partially superseded | 710 | 60 | 650 | 62 | [report](by-migration/20230629155159_world.md#supersession) |
| 20230629175522\_world | world #439 | partially superseded | 431 | 1 | 430 | 99 | [report](by-migration/20230629175522_world.md#supersession) |
| 20230701084715\_world | world #444 | partially superseded | 124 | 19 | 105 | 841 | [report](by-migration/20230701084715_world.md#supersession) |
| 20230701202354\_world | world #451 | partially superseded | 957 | 23 | 934 | 92 | [report](by-migration/20230701202354_world.md#supersession) |
| 20230702060959\_world | world #452 | partially superseded | 1078 | 39 | 1039 | 229 | [report](by-migration/20230702060959_world.md#supersession) |
| 20230702093803\_world | world #454 | partially superseded | 174 | 2 | 172 | 77 | [report](by-migration/20230702093803_world.md#supersession) |
| 20230703185526\_world | world #457 | partially superseded | 299 | 1 | 298 | 84 | [report](by-migration/20230703185526_world.md#supersession) |
| 20230703185905\_world | world #459 | partially superseded | 137 | 4 | 133 | 127 | [report](by-migration/20230703185905_world.md#supersession) |
| 20230703190442\_world | world #460 | partially superseded | 216 | 2 | 214 | 86 | [report](by-migration/20230703190442_world.md#supersession) |
| 20230703200724\_world | world #462 | partially superseded | 68 | 1 | 67 | 53 | [report](by-migration/20230703200724_world.md#supersession) |
| 20230704172635\_world | world #463 | partially superseded | 74 | 2 | 72 | 55 | [report](by-migration/20230704172635_world.md#supersession) |
| 20230704172809\_world | world #464 | partially superseded | 156 | 6 | 150 | 63 | [report](by-migration/20230704172809_world.md#supersession) |
| 20230704173112\_world | world #466 | partially superseded | 100 | 7 | 93 | 88 | [report](by-migration/20230704173112_world.md#supersession) |
| 20230704191823\_world | world #467 | partially superseded | 74 | 9 | 65 | 64 | [report](by-migration/20230704191823_world.md#supersession) |
| 20230704203038\_world | world #468 | partially superseded | 107 | 2 | 105 | 72 | [report](by-migration/20230704203038_world.md#supersession) |
| 20230706165659\_world | world #471 | partially superseded | 64 | 4 | 60 | 66 | [report](by-migration/20230706165659_world.md#supersession) |
| 20230706170002\_world | world #472 | partially superseded | 74 | 2 | 72 | 90 | [report](by-migration/20230706170002_world.md#supersession) |
| 20230706170201\_world | world #473 | partially superseded | 107 | 2 | 105 | 74 | [report](by-migration/20230706170201_world.md#supersession) |
| 20230706170355\_world | world #474 | partially superseded | 68 | 4 | 64 | 65 | [report](by-migration/20230706170355_world.md#supersession) |
| 20230706171920\_world | world #476 | partially superseded | 103 | 2 | 101 | 72 | [report](by-migration/20230706171920_world.md#supersession) |
| 20230706181314\_world | world #478 | partially superseded | 66 | 18 | 48 | 79 | [report](by-migration/20230706181314_world.md#supersession) |
| 20230706182002\_world | world #480 | partially superseded | 66 | 4 | 62 | 60 | [report](by-migration/20230706182002_world.md#supersession) |
| 20230706182138\_world | world #481 | partially superseded | 64 | 2 | 62 | 55 | [report](by-migration/20230706182138_world.md#supersession) |
| 20230706182749\_world | world #484 | partially superseded | 108 | 6 | 102 | 102 | [report](by-migration/20230706182749_world.md#supersession) |
| 20230707202216\_world | world #485 | partially superseded | 584 | 5 | 579 | 193 | [report](by-migration/20230707202216_world.md#supersession) |
| 20230707202447\_world | world #486 | partially superseded | 108 | 4 | 104 | 437 | [report](by-migration/20230707202447_world.md#supersession) |
| 20230707202622\_world | world #487 | partially superseded | 1876 | 19 | 1857 | 733 | [report](by-migration/20230707202622_world.md#supersession) |
| 20230708185644\_world | world #489 | partially superseded | 846 | 6 | 840 | 319 | [report](by-migration/20230708185644_world.md#supersession) |
| 20230709080758\_world | world #490 | partially superseded | 2575 | 39 | 2536 | 1063 | [report](by-migration/20230709080758_world.md#supersession) |
| 20230710150027\_world | world #493 | partially superseded | 223 | 8 | 215 | 86 | [report](by-migration/20230710150027_world.md#supersession) |
| 20230713165825\_world | world #494 | partially superseded | 1554 | 115 | 1439 | 803 | [report](by-migration/20230713165825_world.md#supersession) |
| 20230713194546\_world | world #496 | partially superseded | 118 | 17 | 101 | 60 | [report](by-migration/20230713194546_world.md#supersession) |
| 20230714152456\_world | world #498 | partially superseded | 46 | 2 | 44 | 61 | [report](by-migration/20230714152456_world.md#supersession) |
| 20230714152803\_world | world #500 | partially superseded | 46 | 1 | 45 | 53 | [report](by-migration/20230714152803_world.md#supersession) |
| 20230716193558\_world | world #508 | partially superseded | 73 | 9 | 64 | 142 | [report](by-migration/20230716193558_world.md#supersession) |
| 20230716195542\_world | world #509 | partially superseded | 580 | 115 | 465 | 274 | [report](by-migration/20230716195542_world.md#supersession) |
| 20230726202837\_world | world #517 | partially superseded | 933 | 4 | 929 | 1423 | [report](by-migration/20230726202837_world.md#supersession) |
| 20230729171655\_world | world #520 | partially superseded | 57 | 5 | 52 | 1022 | [report](by-migration/20230729171655_world.md#supersession) |
| 20230820120331\_world | world #527 | partially superseded | 5482 | 35 | 5447 | 3810 | [report](by-migration/20230820120331_world.md#supersession) |
| 20230905021701\_world | world #531 | partially superseded | 1941 | 13 | 1928 | 1024 | [report](by-migration/20230905021701_world.md#supersession) |
| 20230921171542\_world | world #536 | partially superseded | 366 | 11 | 355 | 726 | [report](by-migration/20230921171542_world.md#supersession) |
| 20231017191618\_world | world #546 | partially superseded | 525 | 8 | 517 | 1706 | [report](by-migration/20231017191618_world.md#supersession) |
| 20231111021653\_world | world #579 | partially superseded | 4835 | 20 | 4815 | 6962 | [report](by-migration/20231111021653_world.md#supersession) |
| 20231114072619\_world | world #589 | partially superseded | 377 | 10 | 367 | 59 | [report](by-migration/20231114072619_world.md#supersession) |
| 20231115064630\_world | world #590 | partially superseded | 240 | 2 | 238 | 243 | [report](by-migration/20231115064630_world.md#supersession) |
| 20231126204249\_world | world #599 | partially superseded | 40 | 2 | 38 | 11 | [report](by-migration/20231126204249_world.md#supersession) |
| 20231129213631\_world | world #604 | partially superseded | 73 | 2 | 71 | 31 | [report](by-migration/20231129213631_world.md#supersession) |
| 20231218215828\_world | world #610 | partially superseded | 151 | 9 | 142 | 23 | [report](by-migration/20231218215828_world.md#supersession) |
| 20231219215628\_world | world #613 | partially superseded | 382 | 1 | 381 | 164 | [report](by-migration/20231219215628_world.md#supersession) |
| 20231219225226\_world | world #615 | partially superseded | 253 | 1 | 252 | 119 | [report](by-migration/20231219225226_world.md#supersession) |
| 20231221003521\_world | world #616 | partially superseded | 125 | 30 | 95 | 627 | [report](by-migration/20231221003521_world.md#supersession) |
| 20231222035911\_world | world #617 | partially superseded | 5408 | 2 | 5406 | 4427 | [report](by-migration/20231222035911_world.md#supersession) |
| 20231223061017\_world | world #621 | partially superseded | 197 | 45 | 152 | 122 | [report](by-migration/20231223061017_world.md#supersession) |
| 20231226052448\_world | world #623 | partially superseded | 5302 | 32 | 5270 | 3351 | [report](by-migration/20231226052448_world.md#supersession) |
| 20240120155120\_world | world #642 | partially superseded | 603 | 4 | 599 | 207 | [report](by-migration/20240120155120_world.md#supersession) |
| 20240123220218\_world | world #649 | partially superseded | 139 | 3 | 136 | 51 | [report](by-migration/20240123220218_world.md#supersession) |
| 20240125044358\_world | world #650 | partially superseded | 274 | 6 | 268 | 205 | [report](by-migration/20240125044358_world.md#supersession) |
| 20240125045513\_world | world #651 | partially superseded | 248 | 5 | 243 | 244 | [report](by-migration/20240125045513_world.md#supersession) |
| 20240208163920\_world | world #657 | partially superseded | 772 | 10 | 762 | 506 | [report](by-migration/20240208163920_world.md#supersession) |
| 20240215110536\_world | world #659 | partially superseded | 60 | 3 | 57 | 56 | [report](by-migration/20240215110536_world.md#supersession) |
| 20240402183826\_world | world #675 | partially superseded | 19 | 8 | 11 | 37 | [report](by-migration/20240402183826_world.md#supersession) |
| 20240403044811\_world | world #677 | partially superseded | 159 | 1 | 158 | 88 | [report](by-migration/20240403044811_world.md#supersession) |
| 20240413183703\_world | world #691 | partially superseded | 172 | 21 | 151 | 449 | [report](by-migration/20240413183703_world.md#supersession) |
| 20240424220555\_world | world #697 | partially superseded | 758 | 547 | 211 | 228 | [report](by-migration/20240424220555_world.md#supersession) |
| 20240430043145\_world | world #699 | partially superseded | 1163 | 45 | 1118 | 382 | [report](by-migration/20240430043145_world.md#supersession) |
| 20240611051049\_world | world #706 | partially superseded | 40 | 4 | 36 | 23 | [report](by-migration/20240611051049_world.md#supersession) |
| 20240620215210\_world | world #715 | partially superseded | 252 | 14 | 238 | 177 | [report](by-migration/20240620215210_world.md#supersession) |
| 20240925141713\_world | world #733 | partially superseded | 25 | 8 | 17 | 510 | [report](by-migration/20240925141713_world.md#supersession) |
| 20240925160750\_world | world #734 | partially superseded | 435 | 15 | 420 | 884 | [report](by-migration/20240925160750_world.md#supersession) |
| 20241027164727\_world | world #747 | partially superseded | 6966 | 420 | 6546 | 1677 | [report](by-migration/20241027164727_world.md#supersession) |
| 20241029210259\_world | world #748 | partially superseded | 176 | 5 | 171 | 29 | [report](by-migration/20241029210259_world.md#supersession) |
| 20241110044245\_world | world #749 | partially superseded | 1100 | 9 | 1091 | 1860 | [report](by-migration/20241110044245_world.md#supersession) |
| 20241115100757\_world | world #750 | partially superseded | 532 | 24 | 508 | 1893 | [report](by-migration/20241115100757_world.md#supersession) |
| 20241117202208\_world | world #754 | partially superseded | 2 | 1 | 1 | 17 | [report](by-migration/20241117202208_world.md#supersession) |
| 20241206234605\_world | world #759 | partially superseded | 713 | 15 | 698 | 258 | [report](by-migration/20241206234605_world.md#supersession) |
| 20241208173715\_world | world #761 | partially superseded | 1858 | 109 | 1749 | 3572 | [report](by-migration/20241208173715_world.md#supersession) |
| 20241211105148\_world | world #762 | partially superseded | 742 | 17 | 725 | 150 | [report](by-migration/20241211105148_world.md#supersession) |
| 20241214084907\_world | world #768 | partially superseded | 300 | 7 | 293 | 1641 | [report](by-migration/20241214084907_world.md#supersession) |
| 20241217175923\_world | world #769 | partially superseded | 3506 | 33 | 3473 | 1037 | [report](by-migration/20241217175923_world.md#supersession) |
| 20241226193319\_world | world #772 | partially superseded | 36 | 1 | 35 | 5919 | [report](by-migration/20241226193319_world.md#supersession) |
| 20250113175252\_world | world #780 | partially superseded | 4852 | 157 | 4695 | 3610 | [report](by-migration/20250113175252_world.md#supersession) |
| 20250115160403\_world | world #781 | partially superseded | 2787 | 72 | 2715 | 1852 | [report](by-migration/20250115160403_world.md#supersession) |
| 20250116164951\_world | world #782 | partially superseded | 1071 | 2 | 1069 | 1066 | [report](by-migration/20250116164951_world.md#supersession) |
| 20250119111454\_world | world #784 | partially superseded | 2238 | 62 | 2176 | 1752 | [report](by-migration/20250119111454_world.md#supersession) |
| 20250120195612\_world | world #785 | partially superseded | 3068 | 107 | 2961 | 3524 | [report](by-migration/20250120195612_world.md#supersession) |
| 20250123162441\_world | world #786 | partially superseded | 128 | 1 | 127 | 172 | [report](by-migration/20250123162441_world.md#supersession) |
| 20250124173349\_world | world #788 | partially superseded | 706 | 15 | 691 | 994 | [report](by-migration/20250124173349_world.md#supersession) |
| 20250126113006\_world | world #789 | partially superseded | 3163 | 424 | 2739 | 1360 | [report](by-migration/20250126113006_world.md#supersession) |
| 20250127175515\_world | world #790 | partially superseded | 626 | 279 | 347 | 538 | [report](by-migration/20250127175515_world.md#supersession) |
| 20250128172318\_world | world #791 | partially superseded | 411 | 172 | 239 | 806 | [report](by-migration/20250128172318_world.md#supersession) |
| 20250130185811\_world | world #792 | partially superseded | 887 | 355 | 532 | 1222 | [report](by-migration/20250130185811_world.md#supersession) |
| 20250202121121\_world | world #793 | partially superseded | 60 | 1 | 59 | 51 | [report](by-migration/20250202121121_world.md#supersession) |
| 20250202161500\_world | world #794 | partially superseded | 1035 | 216 | 819 | 1504 | [report](by-migration/20250202161500_world.md#supersession) |
| 20250203210559\_world | world #795 | partially superseded | 333 | 3 | 330 | 410 | [report](by-migration/20250203210559_world.md#supersession) |
| 20250204171708\_world | world #796 | partially superseded | 209 | 1 | 208 | 219 | [report](by-migration/20250204171708_world.md#supersession) |
| 20250206163717\_world | world #801 | partially superseded | 429 | 2 | 427 | 339 | [report](by-migration/20250206163717_world.md#supersession) |
| 20250208173536\_world | world #803 | partially superseded | 358 | 8 | 350 | 232 | [report](by-migration/20250208173536_world.md#supersession) |
| 20250209160606\_world | world #805 | partially superseded | 664 | 5 | 659 | 1263 | [report](by-migration/20250209160606_world.md#supersession) |
| 20250211183533\_world | world #807 | partially superseded | 433 | 10 | 423 | 613 | [report](by-migration/20250211183533_world.md#supersession) |
| 20250212174816\_world | world #808 | partially superseded | 325 | 4 | 321 | 410 | [report](by-migration/20250212174816_world.md#supersession) |
| 20250214155403\_world | world #811 | partially superseded | 294 | 2 | 292 | 385 | [report](by-migration/20250214155403_world.md#supersession) |
| 20250215205936\_world | world #812 | partially superseded | 810 | 4 | 806 | 1086 | [report](by-migration/20250215205936_world.md#supersession) |
| 20250216202539\_world | world #813 | partially superseded | 1887 | 525 | 1362 | 1942 | [report](by-migration/20250216202539_world.md#supersession) |
| 20250220204937\_world | world #823 | partially superseded | 346 | 2 | 344 | 1132 | [report](by-migration/20250220204937_world.md#supersession) |
| 20250222202917\_world | world #826 | partially superseded | 1245 | 12 | 1233 | 272 | [report](by-migration/20250222202917_world.md#supersession) |
| 20250223093249\_world | world #827 | partially superseded | 937 | 3 | 934 | 217 | [report](by-migration/20250223093249_world.md#supersession) |
| 20250228195124\_world | world #835 | partially superseded | 1052 | 215 | 837 | 899 | [report](by-migration/20250228195124_world.md#supersession) |
| 20250310183859\_world | world #841 | partially superseded | 701 | 80 | 621 | 1689 | [report](by-migration/20250310183859_world.md#supersession) |
| 20250310213622\_world | world #842 | partially superseded | 9 | 7 | 2 | 27 | [report](by-migration/20250310213622_world.md#supersession) |
| 20250312171132\_world | world #844 | partially superseded | 56 | 13 | 43 | 163 | [report](by-migration/20250312171132_world.md#supersession) |
| 20250312190854\_world | world #845 | partially superseded | 195 | 124 | 71 | 840 | [report](by-migration/20250312190854_world.md#supersession) |
| 20250320032550\_world | world #850 | partially superseded | 713 | 1 | 712 | 569 | [report](by-migration/20250320032550_world.md#supersession) |
| 20250526190513\_world | world #889 | partially superseded | 1868 | 186 | 1682 | 942 | [report](by-migration/20250526190513_world.md#supersession) |
| 20250611200022\_world | world #899 | partially superseded | 882 | 1 | 881 | 790 | [report](by-migration/20250611200022_world.md#supersession) |
| 20250613132135\_world | world #901 | partially superseded | 75 | 21 | 54 | 63 | [report](by-migration/20250613132135_world.md#supersession) |
| 20250721160556\_world | world #913 | partially superseded | 1719 | 960 | 759 | 311 | [report](by-migration/20250721160556_world.md#supersession) |
| 20250731071647\_world | world #916 | partially superseded | 147 | 70 | 77 | 57 | [report](by-migration/20250731071647_world.md#supersession) |
| 20250802133158\_world | world #919 | partially superseded | 2297 | 8 | 2289 | 1687 | [report](by-migration/20250802133158_world.md#supersession) |
| 20250802134639\_world | world #920 | partially superseded | 11 | 3 | 8 | 27 | [report](by-migration/20250802134639_world.md#supersession) |
| 20250802134842\_world | world #921 | partially superseded | 36 | 9 | 27 | 55 | [report](by-migration/20250802134842_world.md#supersession) |
| 20250906113117\_world | world #929 | partially superseded | 32098 | 5 | 32093 | 1943 | [report](by-migration/20250906113117_world.md#supersession) |
| 20250908093740\_world | world #931 | partially superseded | 5655 | 260 | 5395 | 457 | [report](by-migration/20250908093740_world.md#supersession) |
| 20250908170152\_world | world #932 | partially superseded | 5752 | 390 | 5362 | 417 | [report](by-migration/20250908170152_world.md#supersession) |
| 20251006231602\_world | world #934 | partially superseded | 197 | 7 | 190 | 104 | [report](by-migration/20251006231602_world.md#supersession) |
| 20251022020013\_world | world #942 | partially superseded | 2419 | 199 | 2220 | 1531 | [report](by-migration/20251022020013_world.md#supersession) |
| 20251106170051\_world | world #950 | partially superseded | 8161 | 484 | 7677 | 2803 | [report](by-migration/20251106170051_world.md#supersession) |
| 20251129122735\_world | world #954 | partially superseded | 7829 | 150 | 7679 | 464 | [report](by-migration/20251129122735_world.md#supersession) |
| 20251222225458\_world | world #969 | partially superseded | 927 | 7 | 920 | 258 | [report](by-migration/20251222225458_world.md#supersession) |
| 20251228165431\_world | world #979 | partially superseded | 346 | 259 | 87 | 318 | [report](by-migration/20251228165431_world.md#supersession) |
| 20260101094751\_world | world #981 | partially superseded | 190 | 144 | 46 | 386 | [report](by-migration/20260101094751_world.md#supersession) |
| 20260101095213\_world | world #982 | partially superseded | 427 | 46 | 381 | 201 | [report](by-migration/20260101095213_world.md#supersession) |
| 20260102094534\_world | world #984 | partially superseded | 433 | 47 | 386 | 193 | [report](by-migration/20260102094534_world.md#supersession) |
| 20260111100230\_world | world #989 | partially superseded | 1073 | 96 | 977 | 461 | [report](by-migration/20260111100230_world.md#supersession) |
| 20260301144837\_world | world #991 | partially superseded | 665 | 46 | 619 | 293 | [report](by-migration/20260301144837_world.md#supersession) |
| 20260301145143\_world | world #992 | partially superseded | 111 | 12 | 99 | 58 | [report](by-migration/20260301145143_world.md#supersession) |
| 20260301150201\_world | world #993 | partially superseded | 316 | 31 | 285 | 261 | [report](by-migration/20260301150201_world.md#supersession) |
| 20260301152834\_world | world #994 | partially superseded | 237 | 25 | 212 | 156 | [report](by-migration/20260301152834_world.md#supersession) |
| 20260301153517\_world | world #995 | partially superseded | 118 | 13 | 105 | 79 | [report](by-migration/20260301153517_world.md#supersession) |
| 20260301162905\_world | world #996 | partially superseded | 157 | 16 | 141 | 90 | [report](by-migration/20260301162905_world.md#supersession) |
| 20260302083859\_world | world #997 | partially superseded | 189 | 20 | 169 | 86 | [report](by-migration/20260302083859_world.md#supersession) |
| 20260303145540\_world | world #998 | partially superseded | 189 | 20 | 169 | 89 | [report](by-migration/20260303145540_world.md#supersession) |
| 20260303150148\_world | world #999 | partially superseded | 308 | 32 | 276 | 156 | [report](by-migration/20260303150148_world.md#supersession) |
| 20260303150410\_world | world #1000 | partially superseded | 111 | 12 | 99 | 109 | [report](by-migration/20260303150410_world.md#supersession) |
| 20260315101227\_world | world #1002 | partially superseded | 291 | 36 | 255 | 251 | [report](by-migration/20260315101227_world.md#supersession) |
| 20260315163729\_world | world #1003 | partially superseded | 163 | 21 | 142 | 127 | [report](by-migration/20260315163729_world.md#supersession) |
| 20260319151238\_world | world #1005 | partially superseded | 221 | 162 | 59 | 231 | [report](by-migration/20260319151238_world.md#supersession) |
| 20260319203329\_world | world #1007 | partially superseded | 213 | 161 | 52 | 235 | [report](by-migration/20260319203329_world.md#supersession) |
| 20260322090533\_world | world #1008 | partially superseded | 135 | 16 | 119 | 174 | [report](by-migration/20260322090533_world.md#supersession) |
| 20260322162413\_world | world #1009 | partially superseded | 154 | 12 | 142 | 146 | [report](by-migration/20260322162413_world.md#supersession) |
| 20260323144627\_world | world #1011 | partially superseded | 223 | 28 | 195 | 190 | [report](by-migration/20260323144627_world.md#supersession) |
| 20260323181336\_world | world #1012 | partially superseded | 106 | 5 | 101 | 107 | [report](by-migration/20260323181336_world.md#supersession) |
| 20260324084200\_world | world #1013 | partially superseded | 133 | 16 | 117 | 127 | [report](by-migration/20260324084200_world.md#supersession) |
| 20260324170726\_world | world #1014 | partially superseded | 163 | 21 | 142 | 127 | [report](by-migration/20260324170726_world.md#supersession) |
| 20260324172912\_world | world #1015 | partially superseded | 169 | 10 | 159 | 135 | [report](by-migration/20260324172912_world.md#supersession) |
| 20260325164628\_world | world #1016 | partially superseded | 342 | 42 | 300 | 312 | [report](by-migration/20260325164628_world.md#supersession) |
| 20260326162716\_world | world #1017 | partially superseded | 79 | 5 | 74 | 74 | [report](by-migration/20260326162716_world.md#supersession) |
| 20260327072428\_world | world #1018 | partially superseded | 153 | 11 | 142 | 138 | [report](by-migration/20260327072428_world.md#supersession) |
| 20260327084639\_world | world #1019 | partially superseded | 163 | 21 | 142 | 130 | [report](by-migration/20260327084639_world.md#supersession) |
| 20260329133202\_world | world #1020 | partially superseded | 91 | 12 | 79 | 69 | [report](by-migration/20260329133202_world.md#supersession) |
| 20260330064037\_world | world #1021 | partially superseded | 315 | 20 | 295 | 375 | [report](by-migration/20260330064037_world.md#supersession) |
| 20260330074507\_world | world #1022 | partially superseded | 235 | 30 | 205 | 187 | [report](by-migration/20260330074507_world.md#supersession) |
| 20260330125825\_world | world #1023 | partially superseded | 113 | 10 | 103 | 111 | [report](by-migration/20260330125825_world.md#supersession) |
| 20260330162226\_world | world #1024 | partially superseded | 503 | 42 | 461 | 465 | [report](by-migration/20260330162226_world.md#supersession) |
| 20260331073922\_world | world #1025 | partially superseded | 135 | 1 | 134 | 157 | [report](by-migration/20260331073922_world.md#supersession) |
| 20260331152721\_world | world #1026 | partially superseded | 92 | 6 | 86 | 94 | [report](by-migration/20260331152721_world.md#supersession) |
| 20260401073732\_world | world #1027 | partially superseded | 85 | 11 | 74 | 74 | [report](by-migration/20260401073732_world.md#supersession) |
| 20260402074733\_world | world #1028 | partially superseded | 190 | 14 | 176 | 171 | [report](by-migration/20260402074733_world.md#supersession) |
| 20260403124822\_world | world #1030 | partially superseded | 173 | 17 | 156 | 232 | [report](by-migration/20260403124822_world.md#supersession) |
| 20260403142051\_world | world #1031 | partially superseded | 85 | 11 | 74 | 69 | [report](by-migration/20260403142051_world.md#supersession) |
| 20260404085149\_world | world #1033 | partially superseded | 537 | 43 | 494 | 457 | [report](by-migration/20260404085149_world.md#supersession) |
| 20260405070628\_world | world #1035 | partially superseded | 178 | 17 | 161 | 160 | [report](by-migration/20260405070628_world.md#supersession) |
| 20260405083544\_world | world #1037 | partially superseded | 242 | 27 | 215 | 242 | [report](by-migration/20260405083544_world.md#supersession) |
| 20260405161744\_world | world #1038 | partially superseded | 693 | 46 | 647 | 553 | [report](by-migration/20260405161744_world.md#supersession) |
| 20260406074746\_world | world #1039 | partially superseded | 416 | 28 | 388 | 323 | [report](by-migration/20260406074746_world.md#supersession) |
| 20260407152428\_world | world #1043 | partially superseded | 158 | 15 | 143 | 140 | [report](by-migration/20260407152428_world.md#supersession) |
| 20260408124641\_world | world #1044 | partially superseded | 830 | 80 | 750 | 718 | [report](by-migration/20260408124641_world.md#supersession) |
| 20260409145906\_world | world #1045 | partially superseded | 396 | 44 | 352 | 278 | [report](by-migration/20260409145906_world.md#supersession) |
| 20260411133649\_world | world #1047 | partially superseded | 543 | 7 | 536 | 545 | [report](by-migration/20260411133649_world.md#supersession) |
| 20260520091620\_world | world #1061 | partially superseded | 3490 | 30 | 3460 | 1118 | [report](by-migration/20260520091620_world.md#supersession) |
| 20260617025134\_world | world #1083 | partially superseded | 2465 | 1 | 2464 | 106 | [report](by-migration/20260617025134_world.md#supersession) |
| 20260624130946\_world | world #1087 | partially superseded | 541 | 7 | 534 | 207 | [report](by-migration/20260624130946_world.md#supersession) |
| 20260711200940\_world | world #1095 | partially superseded | 757 | 21 | 736 | 296 | [report](by-migration/20260711200940_world.md#supersession) |
| 20260713234651\_world | world #1096 | partially superseded | 2296 | 152 | 2144 | 1106 | [report](by-migration/20260713234651_world.md#supersession) |
| 20260717051107\_world | world #1099 | partially superseded | 1838 | 76 | 1762 | 903 | [report](by-migration/20260717051107_world.md#supersession) |
| 20260718064508\_world | world #1102 | partially superseded | 4866 | 76 | 4790 | 107 | [report](by-migration/20260718064508_world.md#supersession) |
| 20260721033241\_world | world #1108 | partially superseded | 381 | 1 | 380 | 845 | [report](by-migration/20260721033241_world.md#supersession) |
| 20260810140059\_world | world #1115 | partially superseded | 792 | 9 | 783 | 1122 | [report](by-migration/20260810140059_world.md#supersession) |
| 20260817171838\_world | world #1120 | partially superseded | 12291 | 1 | 12290 | 5500 | [report](by-migration/20260817171838_world.md#supersession) |
| 20260819075139\_world | world #1122 | partially superseded | 55 | 30 | 25 | 26 | [report](by-migration/20260819075139_world.md#supersession) |
| 20260823080903\_world | world #1128 | partially superseded | 482 | 44 | 438 | 380 | [report](by-migration/20260823080903_world.md#supersession) |
| 20260913120518\_world | world #1141 | partially superseded | 659 | 8 | 651 | 353 | [report](by-migration/20260913120518_world.md#supersession) |
| 20261120083320\_world | world #1148 | partially superseded | 7746 | 9 | 7737 | 1637 | [report](by-migration/20261120083320_world.md#supersession) |
| 20261121113643\_world | world #1149 | partially superseded | 939 | 7 | 932 | 311 | [report](by-migration/20261121113643_world.md#supersession) |
| 20261124213711\_world | world #1151 | partially superseded | 7055 | 8 | 7047 | 1366 | [report](by-migration/20261124213711_world.md#supersession) |
| 20261127164610\_world | world #1152 | partially superseded | 1366 | 6 | 1360 | 320 | [report](by-migration/20261127164610_world.md#supersession) |
| 20261129141345\_world | world #1153 | partially superseded | 2874 | 18 | 2856 | 763 | [report](by-migration/20261129141345_world.md#supersession) |
| 20261204135141\_world | world #1155 | partially superseded | 23 | 18 | 5 | 175 | [report](by-migration/20261204135141_world.md#supersession) |
| 20261204135142\_world | world #1156 | partially superseded | 7720 | 19 | 7701 | 1250 | [report](by-migration/20261204135142_world.md#supersession) |
| 20261212230900\_world | world #1178 | partially superseded | 1388 | 69 | 1319 | 150 | [report](by-migration/20261212230900_world.md#supersession) |
| 20261213150850\_world | world #1182 | partially superseded | 25 | 5 | 20 | 22 | [report](by-migration/20261213150850_world.md#supersession) |
| 20261214124900\_world | world #1195 | partially superseded | 19425 | 3 | 19422 | 8629 | [report](by-migration/20261214124900_world.md#supersession) |
| 20261214182827\_world | world #1198 | partially superseded | 14731 | 4 | 14727 | 5308 | [report](by-migration/20261214182827_world.md#supersession) |
| 20261216140552\_world | world #1205 | partially superseded | 28 | 6 | 22 | 20 | [report](by-migration/20261216140552_world.md#supersession) |
| 20261216141831\_world | world #1206 | partially superseded | 23 | 1 | 22 | 23 | [report](by-migration/20261216141831_world.md#supersession) |
| 20261217130000\_world | world #1230 | partially superseded | 14 | 1 | 13 | 17 | [report](by-migration/20261217130000_world.md#supersession) |
| 20261217130100\_world | world #1231 | partially superseded | 7 | 4 | 3 | 23 | [report](by-migration/20261217130100_world.md#supersession) |

## Exact override edges (all recorded edges)

All 81527 override edge(s) are listed across 41 linked page(s) (nothing omitted), with exact operation references, earlier/later values, intervening reads and reasons. Dependency blockers are visible via each migration's Dependencies section and status flags.

- [Superseded override edges page 1](reports/superseded-001.md)
- [Superseded override edges page 2](reports/superseded-002.md)
- [Superseded override edges page 3](reports/superseded-003.md)
- [Superseded override edges page 4](reports/superseded-004.md)
- [Superseded override edges page 5](reports/superseded-005.md)
- [Superseded override edges page 6](reports/superseded-006.md)
- [Superseded override edges page 7](reports/superseded-007.md)
- [Superseded override edges page 8](reports/superseded-008.md)
- [Superseded override edges page 9](reports/superseded-009.md)
- [Superseded override edges page 10](reports/superseded-010.md)
- [Superseded override edges page 11](reports/superseded-011.md)
- [Superseded override edges page 12](reports/superseded-012.md)
- [Superseded override edges page 13](reports/superseded-013.md)
- [Superseded override edges page 14](reports/superseded-014.md)
- [Superseded override edges page 15](reports/superseded-015.md)
- [Superseded override edges page 16](reports/superseded-016.md)
- [Superseded override edges page 17](reports/superseded-017.md)
- [Superseded override edges page 18](reports/superseded-018.md)
- [Superseded override edges page 19](reports/superseded-019.md)
- [Superseded override edges page 20](reports/superseded-020.md)
- [Superseded override edges page 21](reports/superseded-021.md)
- [Superseded override edges page 22](reports/superseded-022.md)
- [Superseded override edges page 23](reports/superseded-023.md)
- [Superseded override edges page 24](reports/superseded-024.md)
- [Superseded override edges page 25](reports/superseded-025.md)
- [Superseded override edges page 26](reports/superseded-026.md)
- [Superseded override edges page 27](reports/superseded-027.md)
- [Superseded override edges page 28](reports/superseded-028.md)
- [Superseded override edges page 29](reports/superseded-029.md)
- [Superseded override edges page 30](reports/superseded-030.md)
- [Superseded override edges page 31](reports/superseded-031.md)
- [Superseded override edges page 32](reports/superseded-032.md)
- [Superseded override edges page 33](reports/superseded-033.md)
- [Superseded override edges page 34](reports/superseded-034.md)
- [Superseded override edges page 35](reports/superseded-035.md)
- [Superseded override edges page 36](reports/superseded-036.md)
- [Superseded override edges page 37](reports/superseded-037.md)
- [Superseded override edges page 38](reports/superseded-038.md)
- [Superseded override edges page 39](reports/superseded-039.md)
- [Superseded override edges page 40](reports/superseded-040.md)
- [Superseded override edges page 41](reports/superseded-041.md)
