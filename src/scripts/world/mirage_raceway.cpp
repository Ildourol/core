/*
 * TortoiseWoW: the Mirage Raceway races in the Shimmering Flats, ported from
 * TortoiseWoW (src/scripts/events/event_mirage_raceway.cpp).
 *
 * Daisy runs the real race (two racers, quests 50311/50313), Dolores the test
 * race (one racer, 50310/50312). Checkpoints, sheep and speed bonuses come from
 * the world tables miraclerace_checkpoint, miraclerace_creaturespool and
 * miraclerace_gameobject. All state lives on Kalimdor's map thread: gossip
 * and AI updates of these NPCs run there.
 *
 * Tortoise's npc_car_controller is not ported: nothing spawns its creatures
 * (50529, 50531) and nothing ever told it whom to follow.
 */

#include "scriptPCH.h"

enum
{
    // Quests:
    QUEST_GOBLIN_TEST_RACE = 50310,
    QUEST_GNOME_TEST_RACE = 50312,
    QUEST_GOBLIN_REAL_RACE = 50311,
    QUEST_GNOME_REAL_RACE = 50313,
    QUEST_RACE_AGAINST_TIME = 50316,

    // Spells:
    SPELL_SALT_FLATS_RACE_SLOW = 6601,
    SPELL_SALT_FLATS_RACE_SPEED = 6600,
    SPELL_GNOME_CAR = 50061,
    SPELL_GOBLIN_CAR = 50062,
    SPELL_ROOT_SELF = 20548,
    SPELL_SELF_EXPLOSION = 5162,
    SPELL_CLOAKING = 4079,

    // GameObjects:
    GO_CHECKPOINT = 1000039,

    // Races
    RACE_REAL = 1,
    RACE_TEST = 2,

    // Misc:
    MUSIC_RACE = 30215,
    BROADCAST_QUEUE_FOR_RACE = 66113,
};

static std::pair<uint32, uint32> GetQuestsForRace(uint32 raceId)
{
    switch (raceId)
    {
        case RACE_REAL:
            return { QUEST_GOBLIN_REAL_RACE, QUEST_GNOME_REAL_RACE };
        case RACE_TEST:
            return { QUEST_GOBLIN_TEST_RACE, QUEST_GNOME_TEST_RACE };
    }
    return {};
}

static uint32 GetMountForRacer(Player* pPlayer, uint32 raceId)
{
    if (pPlayer->GetQuestStatus(GetQuestsForRace(raceId).first) == QUEST_STATUS_INCOMPLETE)
        return SPELL_GOBLIN_CAR;

    return SPELL_GNOME_CAR;
}

struct RaceCheckpoint
{
    uint32 id;
    Position pos;
    Position camPos;
};

struct RaceSpawn
{
    uint32 entry;
    Position pos;
    uint8 chance;
};

static std::map<uint32 /*raceId*/, std::vector<RaceCheckpoint>> g_racesCheckpoints;
static std::map<uint32 /*raceId*/, std::vector<RaceSpawn>> g_racesCreatures;
static std::map<uint32 /*raceId*/, std::vector<RaceSpawn>> g_racesGameobjects;
static std::map<uint32 /*raceId*/, ObjectGuidSet /*players*/> g_raceGuids;
static std::map<uint32 /*raceId*/, std::map<ObjectGuid /*player*/, std::vector<bool>>> g_raceCheckpoints;
static std::map<uint32 /*npcGuid*/, uint32 /*raceId*/> g_startedRaces;

static uint32 GetStartedRaceForManager(uint32 guid)
{
    auto itr = g_startedRaces.find(guid);
    return itr == g_startedRaces.end() ? 0 : itr->second;
}

static bool IsPlayerQueuedForRace(Player* pPlayer)
{
    for (auto const& itrRace : g_raceGuids)
        if (itrRace.second.find(pPlayer->GetObjectGuid()) != itrRace.second.end())
            return true;

    return false;
}

struct go_race_checkpoint : public GameObjectAI
{
    explicit go_race_checkpoint(GameObject* pGo) : GameObjectAI(pGo) {}

    uint32 m_point = 0;

    void UpdateAI(uint32 const uiDiff) override
    {
        if (g_startedRaces.empty())
        {
            me->AddObjectToRemoveList();
            return;
        }

        for (auto const& itr : g_startedRaces)
        {
            for (auto& itr2 : g_raceCheckpoints[itr.second])
            {
                if (m_point >= itr2.second.size() || itr2.second[m_point])
                    continue;

                if (Player* pRacer = me->GetMap()->GetPlayer(itr2.first))
                {
                    if (pRacer->IsWithinDist(me, 15.0f))
                    {
                        me->DestroyForPlayer(pRacer);
                        itr2.second[m_point] = true;
                    }
                }
            }
        }

        GameObjectAI::UpdateAI(uiDiff);
    }
};

GameObjectAI* GetAI_go_race_checkpoint(GameObject* gameobject)
{
    return new go_race_checkpoint(gameobject);
}

struct npc_race_manager : public ScriptedAI
{
    npc_race_manager(Creature* pCreature, uint32 raceId, uint32 requiredPlayers) : ScriptedAI(pCreature),
        m_raceId(raceId), m_requiredPlayers(requiredPlayers)
    {
        LoadRacesFromDb();
    }

    uint32 m_raceId;
    uint32 m_requiredPlayers;
    uint32 m_countdownTimer = 0;
    uint32 m_countdownCount = 0;

    static void LoadSpawns(char const* table, uint32 raceId, std::vector<RaceSpawn>& spawns)
    {
        spawns.clear();
        std::unique_ptr<QueryResult> result = WorldDatabase.PQuery("SELECT `entry`, `chance`, `positionx`, `positiony`, `positionz` "
            "FROM `%s` WHERE `raceid` = %u", table, raceId);
        if (!result)
            return;

        do
        {
            Field* fields = result->Fetch();
            spawns.push_back(RaceSpawn{ fields[0].GetUInt32(),
                Position(fields[2].GetFloat(), fields[3].GetFloat(), fields[4].GetFloat(), 0.0f),
                uint8(std::min(fields[1].GetUInt32(), 100u)) });
        } while (result->NextRow());
    }

    void LoadRacesFromDb()
    {
        std::vector<RaceCheckpoint>& checkpoints = g_racesCheckpoints[m_raceId];
        checkpoints.clear();

        std::unique_ptr<QueryResult> result = WorldDatabase.PQuery("SELECT `id`, `positionx`, `positiony`, `positionz`, `cameraposx`, `cameraposy`, `cameraposz` "
            "FROM `miraclerace_checkpoint` WHERE `raceid` = %u ORDER BY `id` ASC", m_raceId);
        if (!result)
        {
            sLog.Out(LOG_DBERROR, LOG_LVL_MINIMAL, "Mirage Raceway: no checkpoints for race %u in `miraclerace_checkpoint`", m_raceId);
            return;
        }

        do
        {
            Field* fields = result->Fetch();
            checkpoints.push_back(RaceCheckpoint{ fields[0].GetUInt32(),
                Position(fields[1].GetFloat(), fields[2].GetFloat(), fields[3].GetFloat(), 0.0f),
                Position(fields[4].GetFloat(), fields[5].GetFloat(), fields[6].GetFloat(), 0.0f) });
        } while (result->NextRow());

        LoadSpawns("miraclerace_creaturespool", m_raceId, g_racesCreatures[m_raceId]);
        LoadSpawns("miraclerace_gameobject", m_raceId, g_racesGameobjects[m_raceId]);
    }

    void Reset() override {}

    void SpawnRaceObjects(uint32 raceId)
    {
        std::vector<RaceCheckpoint> const& checkpoints = g_racesCheckpoints[raceId];
        for (uint32 i = 1; i < checkpoints.size(); ++i)
        {
            RaceCheckpoint const& point = checkpoints[i];
            if (GameObject* pGo = m_creature->SummonGameObject(GO_CHECKPOINT, point.pos.x, point.pos.y, point.pos.z, point.pos.o))
                if (go_race_checkpoint* pAI = dynamic_cast<go_race_checkpoint*>(pGo->AI()))
                    pAI->m_point = i;
        }

        for (auto const& itr : g_racesCreatures[raceId])
            if (roll_chance_u(itr.chance))
                m_creature->SummonCreature(itr.entry, itr.pos.x, itr.pos.y, itr.pos.z, itr.pos.o, TEMPSUMMON_TIMED_COMBAT_OR_CORPSE_DESPAWN, 300000, true);

        for (auto const& itr : g_racesGameobjects[raceId])
            if (roll_chance_u(itr.chance))
                m_creature->SummonGameObject(itr.entry, itr.pos.x, itr.pos.y, itr.pos.z, itr.pos.o);
    }

    void SendToRacers(ObjectGuidSet const& racers, char const* text)
    {
        for (auto const& guid : racers)
            if (Player* pRacer = m_creature->GetMap()->GetPlayer(guid))
                pRacer->GetSession()->SendAreaTriggerMessage("%s", text);
    }

    void StartRace(uint32 raceId)
    {
        std::vector<RaceCheckpoint> const& checkpoints = g_racesCheckpoints[raceId];
        if (checkpoints.empty())
            return;

        g_startedRaces[m_creature->GetGUIDLow()] = raceId;
        g_raceCheckpoints[raceId].clear();

        RaceCheckpoint const& startPoint = checkpoints[0];
        uint32 count = 1;
        for (auto const& guid : g_raceGuids[raceId])
        {
            std::vector<bool>& reached = g_raceCheckpoints[raceId][guid];
            reached.resize(checkpoints.size());
            reached[0] = true; // skip start point

            Player* pRacer = m_creature->GetMap()->GetPlayer(guid);
            pRacer->CombatStop(true);
            pRacer->RemoveSpellsCausingAura(SPELL_AURA_MOUNTED);
            pRacer->RemoveSpellsCausingAura(SPELL_AURA_TRANSFORM);
            pRacer->CastSpell(pRacer, GetMountForRacer(pRacer, raceId), true);
            pRacer->NearLandTo(startPoint.pos.x, startPoint.pos.y + (count % 2 != 0 ? 2 : -2), startPoint.pos.z, M_PI_F * raceId);
            pRacer->AddAura(SPELL_ROOT_SELF);
            pRacer->GetSession()->SendAreaTriggerMessage("THREE");
            pRacer->PlayDirectMusic(MUSIC_RACE);
            ++count;
        }

        SpawnRaceObjects(raceId);
        m_countdownTimer = 3000;
        m_countdownCount = 0;
    }

    void EndRace(uint32 raceId, bool completeQuest)
    {
        m_creature->MonsterYell("The race has ended!");

        g_startedRaces.erase(m_creature->GetGUIDLow());

        for (auto const& guid : g_raceGuids[raceId])
        {
            if (Player* pRacer = m_creature->GetMap()->GetPlayer(guid))
            {
                if (completeQuest && pRacer->HasAura(GetMountForRacer(pRacer, raceId)))
                {
                    auto quests = GetQuestsForRace(raceId);
                    pRacer->AreaExploredOrEventHappens(quests.first);
                    pRacer->AreaExploredOrEventHappens(quests.second);
                }

                pRacer->RemoveAurasDueToSpell(SPELL_GNOME_CAR);
                pRacer->RemoveAurasDueToSpell(SPELL_GOBLIN_CAR);
                pRacer->RemoveAurasDueToSpell(SPELL_ROOT_SELF);
            }
        }
        g_raceGuids[raceId].clear();
        g_raceCheckpoints[raceId].clear();
    }

    void UpdateAI(uint32 const uiDiff) override
    {
        uint32 const startedRace = GetStartedRaceForManager(m_creature->GetGUIDLow());

        // Check if we can start a race
        if (!startedRace)
        {
            ObjectGuidSet& racers = g_raceGuids[m_raceId];

            // Remove players not on map from queue
            for (auto itr = racers.begin(); itr != racers.end();)
            {
                if (itr->IsEmpty() || !m_creature->GetMap()->GetPlayer(*itr))
                    itr = racers.erase(itr);
                else
                    ++itr;
            }

            if (racers.size() >= m_requiredPlayers)
                StartRace(m_raceId);
        }
        else
        {
            ObjectGuidSet& racers = g_raceGuids[startedRace];

            for (auto const& guid : racers)
            {
                Player* pRacer = m_creature->GetMap()->GetPlayer(guid);
                if (!pRacer || !pRacer->IsAlive())
                {
                    EndRace(startedRace, false);
                    return;
                }

                if (!pRacer->HasAura(SPELL_GNOME_CAR) && !pRacer->HasAura(SPELL_GOBLIN_CAR))
                {
                    m_creature->MonsterYell("$n cancelled the race!", 0, pRacer);
                    EndRace(startedRace, false);
                    return;
                }
            }

            if (m_countdownTimer)
            {
                m_countdownTimer = m_countdownTimer < uiDiff ? 0 : m_countdownTimer - uiDiff;

                if (m_countdownCount == 0 && m_countdownTimer <= 2000)
                {
                    SendToRacers(racers, "TWO");
                    ++m_countdownCount;
                }
                else if (m_countdownCount == 1 && m_countdownTimer <= 1000)
                {
                    SendToRacers(racers, "ONE");
                    ++m_countdownCount;
                }
                else if (m_countdownCount == 2 && m_countdownTimer == 0)
                {
                    SendToRacers(racers, "THE RACE HAS BEGUN");
                    ++m_countdownCount;
                }
            }

            bool hasWinner = false;
            for (auto const& itr : g_raceCheckpoints[m_raceId])
            {
                if (std::find(itr.second.begin(), itr.second.end(), false) != itr.second.end())
                    continue;

                hasWinner = true;
                if (Player* pRacer = m_creature->GetMap()->GetPlayer(itr.first))
                {
                    m_creature->MonsterYell("$n has won the race!", 0, pRacer);
                    pRacer->AreaExploredOrEventHappens(QUEST_RACE_AGAINST_TIME);
                }
            }

            if (hasWinner)
                EndRace(startedRace, true);
        }

        ScriptedAI::UpdateAI(uiDiff);
    }
};

#define GOSSIP_ACTION_JOIN_GOBLIN (GOSSIP_ACTION_INFO_DEF + 1)
#define GOSSIP_ACTION_JOIN_GNOME (GOSSIP_ACTION_INFO_DEF + 2)
#define GOSSIP_ACTION_LEAVE_QUEUE (GOSSIP_ACTION_INFO_DEF + 3)

enum
{
    NPC_TEXT_DAISY_DEFAULT   = 90250,
    NPC_TEXT_DOLORES_DEFAULT = 90251,
    NPC_TEXT_WAITING_GOBLIN  = 90255,
    NPC_TEXT_WAITING_GNOME   = 90256,
    NPC_TEXT_RACE_STARTED    = 90257,
};

bool GossipHello_npc_daisy(Player* pPlayer, Creature* pCreature)
{
    uint32 textId = NPC_TEXT_DAISY_DEFAULT;

    if (!GetStartedRaceForManager(pCreature->GetGUIDLow()))
    {
        if (!IsPlayerQueuedForRace(pPlayer))
        {
            if (g_raceGuids[RACE_REAL].size() < 2)
            {
                if (pPlayer->GetQuestRewardStatus(QUEST_GOBLIN_TEST_RACE) &&
                    pPlayer->GetQuestStatus(QUEST_GOBLIN_REAL_RACE) == QUEST_STATUS_INCOMPLETE)
                {
                    textId = NPC_TEXT_WAITING_GOBLIN;
                    pPlayer->ADD_GOSSIP_ITEM(GOSSIP_ICON_CHAT, "I'll join the Goblin's Team.", GOSSIP_SENDER_MAIN, GOSSIP_ACTION_JOIN_GOBLIN);
                }

                if (pPlayer->GetQuestRewardStatus(QUEST_GNOME_TEST_RACE) &&
                    pPlayer->GetQuestStatus(QUEST_GNOME_REAL_RACE) == QUEST_STATUS_INCOMPLETE)
                {
                    textId = NPC_TEXT_WAITING_GNOME;
                    pPlayer->ADD_GOSSIP_ITEM(GOSSIP_ICON_CHAT, "I'll join the Gnome's Team.", GOSSIP_SENDER_MAIN, GOSSIP_ACTION_JOIN_GNOME);
                }
            }
            else
                textId = NPC_TEXT_RACE_STARTED;
        }

        if ((pPlayer->GetQuestRewardStatus(QUEST_GOBLIN_TEST_RACE) || pPlayer->GetQuestRewardStatus(QUEST_GNOME_TEST_RACE)) &&
            g_raceGuids[RACE_REAL].find(pPlayer->GetObjectGuid()) != g_raceGuids[RACE_REAL].end())
            pPlayer->ADD_GOSSIP_ITEM(GOSSIP_ICON_CHAT, "I want to leave the race queue.", GOSSIP_SENDER_MAIN, GOSSIP_ACTION_LEAVE_QUEUE);
    }

    if (pPlayer->GetQuestRewardStatus(QUEST_GOBLIN_TEST_RACE) || pPlayer->GetQuestRewardStatus(QUEST_GNOME_TEST_RACE))
        pPlayer->PrepareQuestMenu(pCreature->GetObjectGuid());

    pPlayer->SEND_GOSSIP_MENU(textId, pCreature->GetObjectGuid());
    return true;
}

bool GossipSelect_npc_daisy(Player* pPlayer, Creature* pCreature, uint32 /*uiSender*/, uint32 uiAction)
{
    if (uiAction == GOSSIP_ACTION_JOIN_GOBLIN || uiAction == GOSSIP_ACTION_JOIN_GNOME)
    {
        pCreature->MonsterWhisper("Get ready! Shimmering Flats race event is about to start! Make haste if you wish to attend!", pPlayer);
        g_raceGuids[RACE_REAL].insert(pPlayer->GetObjectGuid());
    }
    else if (uiAction == GOSSIP_ACTION_LEAVE_QUEUE)
        g_raceGuids[RACE_REAL].erase(pPlayer->GetObjectGuid());

    pPlayer->CLOSE_GOSSIP_MENU();
    return true;
}

bool GossipHello_npc_dolores(Player* pPlayer, Creature* pCreature)
{
    uint32 textId = NPC_TEXT_DOLORES_DEFAULT;

    if (!IsPlayerQueuedForRace(pPlayer))
    {
        if (!GetStartedRaceForManager(pCreature->GetGUIDLow()))
        {
            if (!pPlayer->GetQuestRewardStatus(QUEST_GOBLIN_TEST_RACE) &&
                pPlayer->GetQuestStatus(QUEST_GOBLIN_TEST_RACE) == QUEST_STATUS_INCOMPLETE)
                pPlayer->ADD_GOSSIP_ITEM(GOSSIP_ICON_CHAT, "I want to test drive the Goblin team's racecar.", GOSSIP_SENDER_MAIN, GOSSIP_ACTION_JOIN_GOBLIN);

            if (!pPlayer->GetQuestRewardStatus(QUEST_GNOME_TEST_RACE) &&
                pPlayer->GetQuestStatus(QUEST_GNOME_TEST_RACE) == QUEST_STATUS_INCOMPLETE)
                pPlayer->ADD_GOSSIP_ITEM(GOSSIP_ICON_CHAT, "I want to test drive the Gnomish team's racecar..", GOSSIP_SENDER_MAIN, GOSSIP_ACTION_JOIN_GNOME);
        }
        else
            textId = NPC_TEXT_RACE_STARTED;
    }

    pPlayer->SEND_GOSSIP_MENU(textId, pCreature->GetObjectGuid());
    return true;
}

bool GossipSelect_npc_dolores(Player* pPlayer, Creature* pCreature, uint32 /*uiSender*/, uint32 uiAction)
{
    if (uiAction == GOSSIP_ACTION_JOIN_GOBLIN || uiAction == GOSSIP_ACTION_JOIN_GNOME)
    {
        pCreature->MonsterWhisper("You are registered for a test race.", pPlayer);
        g_raceGuids[RACE_TEST].insert(pPlayer->GetObjectGuid());
    }

    pPlayer->CLOSE_GOSSIP_MENU();
    return true;
}

bool QuestAccept_npc_daisy(Player* /*pPlayer*/, Creature* pCreature, Quest const* pQuest)
{
    if (pQuest->GetQuestId() == QUEST_RACE_AGAINST_TIME)
        pCreature->MonsterSay(BROADCAST_QUEUE_FOR_RACE);

    return false;
}

struct go_speed_up : public GameObjectAI
{
    explicit go_speed_up(GameObject* pGo) : GameObjectAI(pGo) {}

    void UpdateAI(uint32 const uiDiff) override
    {
        if (g_startedRaces.empty())
        {
            me->AddObjectToRemoveList();
            return;
        }

        for (auto const& itr : g_startedRaces)
        {
            for (auto const& guid : g_raceGuids[itr.second])
            {
                if (Player* pRacer = me->GetMap()->GetPlayer(guid))
                {
                    if (pRacer->IsWithinDist(me, 5.0f))
                    {
                        pRacer->CastSpell(pRacer, SPELL_SALT_FLATS_RACE_SPEED, true);
                        me->DestroyForPlayer(pRacer);
                    }
                }
            }
        }

        GameObjectAI::UpdateAI(uiDiff);
    }
};

GameObjectAI* GetAI_go_speed_up(GameObject* gameobject)
{
    return new go_speed_up(gameobject);
}

struct npc_race_sheep : public ScriptedAI
{
    explicit npc_race_sheep(Creature* pCreature) : ScriptedAI(pCreature) {}

    void Reset() override
    {
        m_creature->EnableMoveInLosEvent();
    }

    void UpdateAI(uint32 const uiDiff) override
    {
        if (g_startedRaces.empty())
        {
            m_creature->DespawnOrUnsummon();
            return;
        }

        for (auto const& itr : g_startedRaces)
        {
            for (auto const& guid : g_raceGuids[itr.second])
            {
                Player* pRacer = m_creature->GetMap()->GetPlayer(guid);
                if (pRacer && pRacer->IsWithinDist(m_creature, 3.0f) && !pRacer->HasAura(SPELL_CLOAKING))
                {
                    pRacer->AddAura(SPELL_SALT_FLATS_RACE_SLOW);
                    m_creature->CastSpell(m_creature->GetPositionX(), m_creature->GetPositionY(), m_creature->GetPositionZ(), SPELL_SELF_EXPLOSION, true);
                    m_creature->DespawnOrUnsummon(1000);
                    return;
                }
            }
        }

        ScriptedAI::UpdateAI(uiDiff);
    }
};

CreatureAI* GetAI_npc_race_sheep(Creature* pCreature)
{
    return new npc_race_sheep(pCreature);
}

// Kogram Redcrag greets players who glide in on the raceway's mount.
struct npc_landing_siteAI : public ScriptedAI
{
    explicit npc_landing_siteAI(Creature* pCreature) : ScriptedAI(pCreature)
    {
        Reset();
    }

    std::map<ObjectGuid, time_t> m_greeted;

    void Reset() override
    {
        m_creature->EnableMoveInLosEvent();
    }

    void MoveInLineOfSight(Unit* pWho) override
    {
        if (!pWho || !pWho->IsPlayer() || pWho->GetMountID() != 18510 || pWho->HasAura(130) ||
            !m_creature->IsWithinDistInMap(pWho, 200.0f))
            return;

        // Tortoise greeted on every movement update: once a minute per player is enough.
        time_t const now = time(nullptr);
        time_t& last = m_greeted[pWho->GetObjectGuid()];
        if (now - last < MINUTE)
            return;
        last = now;

        m_creature->MonsterSay("Ugh, another one... Welcome to tha Mirage Raceway, $N!", 0, pWho);
        m_creature->MonsterWhisper("Ya go ahead and talk to Jizzle Grikbot or Gregor Fizzwuzz ta git ya on track in all manner of meanings.", pWho);
        m_creature->HandleEmoteCommand(EMOTE_ONESHOT_SALUTE);
    }
};

CreatureAI* GetAI_npc_landing_site(Creature* pCreature)
{
    return new npc_landing_siteAI(pCreature);
}

CreatureAI* GetAI_npc_daisy(Creature* pCreature)
{
    return new npc_race_manager(pCreature, RACE_REAL, 2);
}

CreatureAI* GetAI_npc_dolores(Creature* pCreature)
{
    return new npc_race_manager(pCreature, RACE_TEST, 1);
}

void AddSC_mirage_raceway()
{
    Script* newscript;

    newscript = new Script;
    newscript->Name = "npc_daisy";
    newscript->pGossipHello = &GossipHello_npc_daisy;
    newscript->pGossipSelect = &GossipSelect_npc_daisy;
    newscript->pQuestAcceptNPC = &QuestAccept_npc_daisy;
    newscript->GetAI = &GetAI_npc_daisy;
    newscript->RegisterSelf();

    newscript = new Script;
    newscript->Name = "npc_dolores";
    newscript->pGossipHello = &GossipHello_npc_dolores;
    newscript->pGossipSelect = &GossipSelect_npc_dolores;
    newscript->GetAI = &GetAI_npc_dolores;
    newscript->RegisterSelf();

    newscript = new Script;
    newscript->Name = "go_speed_up";
    newscript->GOGetAI = &GetAI_go_speed_up;
    newscript->RegisterSelf();

    newscript = new Script;
    newscript->Name = "go_race_checkpoint";
    newscript->GOGetAI = &GetAI_go_race_checkpoint;
    newscript->RegisterSelf();

    newscript = new Script;
    newscript->Name = "npc_race_sheep";
    newscript->GetAI = &GetAI_npc_race_sheep;
    newscript->RegisterSelf();

    newscript = new Script;
    newscript->Name = "npc_landing_site";
    newscript->GetAI = &GetAI_npc_landing_site;
    newscript->RegisterSelf();
}
