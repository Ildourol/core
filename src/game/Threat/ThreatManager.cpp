/*
 * Copyright (C) 2005-2011 MaNGOS <http://getmangos.com/>
 * Copyright (C) 2009-2011 MaNGOSZero <https://github.com/mangos/zero>
 * Copyright (C) 2011-2016 Nostalrius <https://nostalrius.org>
 * Copyright (C) 2016-2017 Elysium Project <https://github.com/elysium-project>
 *
 * This program is free software; you can redistribute it and/or modify
 * it under the terms of the GNU General Public License as published by
 * the Free Software Foundation; either version 2 of the License, or
 * (at your option) any later version.
 *
 * This program is distributed in the hope that it will be useful,
 * but WITHOUT ANY WARRANTY; without even the implied warranty of
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
 * GNU General Public License for more details.
 *
 * You should have received a copy of the GNU General Public License
 * along with this program; if not, write to the Free Software
 * Foundation, Inc., 59 Temple Place, Suite 330, Boston, MA  02111-1307  USA
 */

#include "ThreatManager.h"
#include "SpellAuras.h"
#include "ScriptMgr.h"
#include "Creature.h"
#include "CreatureAI.h"
#include "Map.h"
#include "Player.h"
#include "ObjectAccessor.h"
#include "UnitEvents.h"
#include "TargetedMovementGenerator.h"
#include "Chat.h"
#include "Group.h"

//==============================================================
//================= ThreatCalcHelper ===========================
//==============================================================

float ThreatCalcHelper::CalcThreat(Unit* pHatedUnit, float threat, bool crit, SpellSchoolMask schoolMask, SpellEntry const* pThreatSpell, int32 additionalSpellThreatPct)
{
    // all flat mods applied early
    if (!threat)
        return 0.0f;

    if (pThreatSpell)
    {
        float const additionalSpellThreat = threat * additionalSpellThreatPct / 100.0f;
        if (Player* modOwner = pHatedUnit->GetSpellModOwner())
            modOwner->ApplySpellMod(pThreatSpell->Id, SPELLMOD_THREAT, threat);
        threat += additionalSpellThreat;

        if (crit)
            threat *= pHatedUnit->GetTotalAuraMultiplierByMiscMask(SPELL_AURA_MOD_CRITICAL_THREAT, schoolMask);
    }

    threat = pHatedUnit->ApplyTotalThreatModifier(threat, schoolMask);

    // TortoiseWoW: aura scripts changing threat
    Unit::SpellAuraHolderMap const& auraHolders = pHatedUnit->GetSpellAuraHolderMap();
    for (auto const& holderItr : auraHolders)
    {
        SpellAuraHolder* holder = holderItr.second;
        if (!holder || !holder->GetAuraScript())
            continue;

        for (int32 i = 0; i < MAX_EFFECT_INDEX; ++i)
            if (Aura* aura = holder->GetAuraByEffectIndex(SpellEffectIndex(i)))
                holder->GetAuraScript()->OnThreatCalculate(aura, pThreatSpell, schoolMask, threat);
    }

    return threat;
}

//============================================================
//================= HostileReference ==========================
//============================================================

HostileReference::HostileReference(Unit* pUnit, ThreatManager *pThreatManager, float threat)
{
    iThreat = threat;
    iTempThreatModifyer = 0.0f;
    link(pUnit, pThreatManager);
    iUnitGuid = pUnit->GetObjectGuid();
    iOnline = true;
    iAccessible = true;
}

//============================================================
// Tell our refTo (target) object that we have a link
void HostileReference::targetObjectBuildLink()
{
    getTarget()->AddHatedBy(this);
}

//============================================================
// Tell our refTo (taget) object, that the link is cut
void HostileReference::targetObjectDestroyLink()
{
    getTarget()->RemoveHatedBy(this);
}

//============================================================
// Tell our refFrom (source) object, that the link is cut (Target destroyed)

void HostileReference::sourceObjectDestroyLink()
{
    setOnlineOfflineState(false);
}

//============================================================
// Inform the source, that the status of the reference changed

void HostileReference::fireStatusChanged(ThreatRefStatusChangeEvent& pThreatRefStatusChangeEvent)
{
    if (getSource())
        getSource()->processThreatEvent(&pThreatRefStatusChangeEvent);
}

//============================================================

void HostileReference::addThreat(float pMod)
{
    iThreat += pMod;
    if (iThreat < 0)
        iThreat = 0;

    // the threat is changed. Source and target unit have to be availabe
    // if the link was cut before relink it again
    if (!isOnline())
        updateOnlineStatus();
    if (pMod != 0.0f)
    {
        ThreatRefStatusChangeEvent event(UEV_THREAT_REF_THREAT_CHANGE, this, pMod);
        fireStatusChanged(event);
    }

    if (isValid() && pMod >= 0)
    {
        Unit* pVictimOwner = getTarget()->GetOwner();
        if (pVictimOwner && pVictimOwner->IsTargetableBy(getSource()->getOwner()))
            getSource()->addThreat(pVictimOwner, 0.0f);     // create a threat to the owner of a pet, if the pet attacks
    }
}

//============================================================
// check, if source can reach target and set the status

void HostileReference::updateOnlineStatus()
{
    bool online = false;
    bool accessible = false;

    if (!isValid())
    {
        if (Unit* target = ObjectAccessor::GetUnit(*getSourceUnit(), getUnitGuid()))
            link(target, getSource());
    }
    // only check for online status if
    // ref is valid
    // target is no player or not gamemaster
    // target is not in flight
    if (isValid() &&
            (getTarget()->GetTypeId() != TYPEID_PLAYER || !((Player*)getTarget())->IsGameMaster()) &&
            !getTarget()->IsTaxiFlying())
        online = true;

    setAccessibleState(accessible);
    setOnlineOfflineState(online);
}

//============================================================
// set the status and fire the event on status change

void HostileReference::setOnlineOfflineState(bool pIsOnline)
{
    if (iOnline != pIsOnline)
    {
        iOnline = pIsOnline;
        if (!iOnline)
            setAccessibleState(false);                      // if not online that not accessable as well

        ThreatRefStatusChangeEvent event(UEV_THREAT_REF_ONLINE_STATUS, this);
        fireStatusChanged(event);
    }
}

//============================================================

void HostileReference::setAccessibleState(bool pIsAccessible)
{
    if (iAccessible != pIsAccessible)
    {
        iAccessible = pIsAccessible;

        ThreatRefStatusChangeEvent event(UEV_THREAT_REF_ASSECCIBLE_STATUS, this);
        fireStatusChanged(event);
    }
}

//============================================================
// prepare the reference for deleting
// this is called be the target

void HostileReference::removeReference()
{
    invalidate();

    ThreatRefStatusChangeEvent event(UEV_THREAT_REF_REMOVE_FROM_LIST, this);
    fireStatusChanged(event);
}

//============================================================

Unit* HostileReference::getSourceUnit()
{
    return (getSource()->getOwner());
}

//============================================================
//================ ThreatContainer ===========================
//============================================================

void ThreatContainer::clearReferences()
{
    for (ThreatList::const_iterator i = iThreatList.begin(); i != iThreatList.end(); ++i)
    {
        (*i)->unlink();
        delete(*i);
    }
    iThreatList.clear();
}

//============================================================
// Return the HostileReference or nullptr if not found
HostileReference* ThreatContainer::getReferenceByTarget(Unit* pVictim)
{
    if (!pVictim)
        return nullptr;

    HostileReference* result = nullptr;
    ObjectGuid guid = pVictim->GetObjectGuid();
    for (const auto i : iThreatList)
    {
        if (i->getUnitGuid() == guid)
        {
            result = i;
            break;
        }
    }

    return result;
}

//============================================================
// Add the threat, if we find the reference

HostileReference* ThreatContainer::addThreat(Unit* pVictim, float threat)
{
    if (!pVictim)
        return nullptr;

    HostileReference* ref = getReferenceByTarget(pVictim);
    if (ref)
        ref->addThreat(threat);
    return ref;
}

//============================================================

void ThreatContainer::modifyThreatPercent(Unit* pVictim, int32 pPercent)
{
    if (HostileReference* ref = getReferenceByTarget(pVictim))
    {
        if (pPercent < -100)
        {
            ref->removeReference();
            delete ref;
        }
        else
            ref->addThreatPercent(pPercent);
    }
}

//============================================================

bool HostileReferenceSortPredicate(HostileReference const* lhs, HostileReference const* rhs)
{
    // std::list::sort ordering predicate must be: (Pred(x,y)&&Pred(y,x))==false
    return lhs->getThreat() > rhs->getThreat();             // reverse sorting
}

//============================================================
// Check if the list is dirty and sort if necessary

void ThreatContainer::update()
{
    if (iDirty && iThreatList.size() > 1)
        iThreatList.sort(HostileReferenceSortPredicate);
    iDirty = false;
}

//============================================================
// return the next best victim
// could be the current victim

HostileReference* ThreatContainer::selectNextVictim(Creature* pAttacker, HostileReference* pCurrentVictim)
{
    if (!pAttacker)
        return nullptr;

    HostileReference* currentRef = nullptr;
    bool found = false;
    bool allowLowPriorityTargets = false;
    bool attackerImmobilized = pAttacker->HasUnitState(UNIT_STATE_CAN_NOT_MOVE);

    for (int attempt = 0; attempt < 2 && !found; ++attempt)
    {
        if (attempt) // Second attempt
            allowLowPriorityTargets = true;

        for (ThreatList::const_iterator iter = iThreatList.begin(); iter != iThreatList.end() && !found;)
        {
            currentRef = (*iter);

            Unit* target = currentRef->getTarget();
            MANGOS_ASSERT(target);                              // if the ref has status online the target must be there !

            bool outOfThreatArea = pAttacker->IsOutOfThreatArea(target);
            bool validAttackTarget = pAttacker->IsValidAttackTarget(target);

            if (outOfThreatArea)
                return nullptr;

            if (!validAttackTarget)
            {
                if (currentRef == pCurrentVictim)
                    pCurrentVictim = nullptr;
                ++iter;
                continue;
            }

            // Skip this unit if low priority
            if (!allowLowPriorityTargets)
            {
                float attackDistance = pAttacker->GetMaxChaseDistance(target);
                // second choice targets are: immune to attacker's autoattack damage school / is secondary threat target (fear, gouge etc) /
                // is outside of attacker's caster chase distance if rooted caster / is unreachable by attacker's melee attacks if rooted melee.
                if ( target->IsImmuneToDamage(pAttacker->GetMeleeDamageSchoolMask()) || target->IsSecondaryThreatTarget() ||
                   ( attackerImmobilized && pAttacker->HasDistanceCasterMovement() &&!target->IsWithinDist(pAttacker, attackDistance, true, SizeFactor::None)) ||
                   ( attackerImmobilized && !pAttacker->CanReachWithMeleeAutoAttack(target)))
                {
                    // current victim is a second choice target, so don't compare threat with it below
                    if (currentRef == pCurrentVictim)
                        pCurrentVictim = nullptr;
                    ++iter;
                    continue;
                }
            }

            if (pCurrentVictim)                             // select 1.3/1.1 better target in comparison current target
            {
                // list sorted and and we check current target, then this is best case
                if (pCurrentVictim == currentRef || currentRef->getThreat() <= 1.1f * pCurrentVictim->getThreat())
                {
                    currentRef = pCurrentVictim;            // for second case
                    found = true;
                    break;
                }

                if ((currentRef->getThreat() > 1.3f * pCurrentVictim->getThreat()) ||
                    (currentRef->getThreat() > 1.1f * pCurrentVictim->getThreat() && pAttacker->CanReachWithMeleeAutoAttack(target)))
                {
                    //implement 110% threat rule for targets in melee range
                    found = true;                           //and 130% rule for targets in ranged distances
                    break;                                  //for selecting alive targets
                }
            }
            else                                            // select any
            {
                found = true;
                break;
            }
            ++iter;
        }
    }
    if (!found)
        currentRef = nullptr;

    return currentRef;
}

//============================================================
//=================== ThreatManager ==========================
//============================================================

ThreatManager::ThreatManager(Unit* owner) : iCurrentVictim(nullptr), iOwner(owner)
{
}

//============================================================

void ThreatManager::clearReferences()
{
    iThreatContainer.clearReferences();
    iThreatOfflineContainer.clearReferences();
    iCurrentVictim = nullptr;
}

//============================================================

void ThreatManager::addThreat(Unit* pVictim, float threat, bool crit, SpellSchoolMask schoolMask, SpellEntry const* pThreatSpell, bool isAssistThreat, int32 additionalSpellThreatPct)
{
    //function deals with adding threat and adding players and pets into ThreatList
    //mobs, NPCs, guards have ThreatList and HateOfflineList
    //players and pets have only InHateListOf
    //HateOfflineList is used co contain unattackable victims (in-flight, in-water, GM etc.)

    // not to self
    if (pVictim == getOwner())
        return;

    // not to GM
    if (!pVictim || (pVictim->GetTypeId() == TYPEID_PLAYER && ((Player*)pVictim)->IsGameMaster()))
        return;

    // not to dead and not for dead
    if (!pVictim->IsAlive() || !getOwner()->IsAlive())
        return;

    MANGOS_ASSERT(getOwner()->GetTypeId() == TYPEID_UNIT);

    // don't add assist threat to targets under hard CC
    // check for fear, blind, freezing trap, reckless charge, banish, etc.
    if (isAssistThreat)
    {
        if (getOwner()->HasUnitState(UNIT_STATE_CONFUSED | UNIT_STATE_FLEEING | UNIT_STATE_ISOLATED) ||
            (getOwner()->HasUnitState(UNIT_STATE_STUNNED) && getOwner()->HasBreakableByDamageAuraType(SPELL_AURA_MOD_STUN, 0)))
        {
            threat = 0.0f;
        }
    }

    float totalThreat = ThreatCalcHelper::CalcThreat(pVictim, threat, crit, schoolMask, pThreatSpell, additionalSpellThreatPct);
    bool const noThreat = pThreatSpell && pThreatSpell->HasAttribute(SPELL_ATTR_EX_NO_THREAT);

    // TortoiseWoW: a totem passes a percentage of the threat against it to its owner (Totemic Alignment)
    if (pVictim->IsCreature() && static_cast<Creature*>(pVictim)->IsTotem())
    {
        Unit* owner = pVictim->GetOwner();
        if (owner && owner->IsAlive() && !(owner->IsPlayer() && static_cast<Player*>(owner)->IsGameMaster()))
        {
            int32 const transferPercent = pVictim->GetTotalAuraModifier(SPELL_AURA_TRANSFER_TOTEM_THREAT);
            if (transferPercent > 0)
            {
                float const transferredThreat = totalThreat * transferPercent / 100.0f;
                addThreatDirectly(owner, transferredThreat, noThreat);
                totalThreat -= transferredThreat;
            }
        }
    }

    addThreatDirectly(pVictim, totalThreat, noThreat);
}

void ThreatManager::addThreatDirectly(Unit* pVictim, float threat, bool noNew)
{
    if (!pVictim || pVictim == getOwner() || !pVictim->IsAlive() || !pVictim->IsInMap(getOwner()))
        return;

    HostileReference* ref = iThreatContainer.addThreat(pVictim, threat);
    // Ref is not in the online refs, search the offline refs next
    if (!ref)
        ref = iThreatOfflineContainer.addThreat(pVictim, threat);

    // there was no ref => create a new one
    if (!ref && !noNew)
    {
        // threat has to be 0 here
        HostileReference* hostileReference = new HostileReference(pVictim, this, 0);
        iThreatContainer.addReference(hostileReference);
        hostileReference->addThreat(threat);                // now we add the real threat
        if (pVictim->GetTypeId() == TYPEID_PLAYER && ((Player*)pVictim)->IsGameMaster())
            hostileReference->setOnlineOfflineState(false); // GM is always offline
    }
}

//============================================================

void ThreatManager::modifyThreatPercent(Unit* pVictim, int32 pPercent)
{
    iThreatContainer.modifyThreatPercent(pVictim, pPercent);
}

//============================================================

Unit* ThreatManager::getHostileTarget()
{
    iThreatContainer.update();
    HostileReference* nextVictim = iThreatContainer.selectNextVictim((Creature*) getOwner(), getCurrentVictim());
    setCurrentVictim(nextVictim);
    return getCurrentVictim() != nullptr ? getCurrentVictim()->getTarget() : nullptr;
}

//============================================================

float ThreatManager::getThreat(Unit* pVictim, bool pAlsoSearchOfflineList)
{
    float threat = 0.0f;
    HostileReference* ref = iThreatContainer.getReferenceByTarget(pVictim);
    if (!ref && pAlsoSearchOfflineList)
        ref = iThreatOfflineContainer.getReferenceByTarget(pVictim);
    if (ref)
        threat = ref->getThreat();
    return threat;
}

//============================================================

void ThreatManager::tauntApply(Unit* pTaunter)
{
    if (HostileReference* ref = iThreatContainer.getReferenceByTarget(pTaunter))
    {
        if (getCurrentVictim() && (ref->getThreat() < getCurrentVictim()->getThreat()))
        {
            // Ok, temp threat is unused
            if (ref->getTempThreatModifyer() == 0.0f)
                ref->setTempThreat(getCurrentVictim()->getThreat());
        }
    }
}

//============================================================

void ThreatManager::tauntFadeOut(Unit* pTaunter)
{
    if (HostileReference* ref = iThreatContainer.getReferenceByTarget(pTaunter))
        ref->resetTempThreat();
}

//============================================================

void ThreatManager::setCurrentVictim(HostileReference* pHostileReference)
{
    iCurrentVictim = pHostileReference;
}

//============================================================
// The hated unit is gone, dead or deleted
// return true, if the event is consumed

void ThreatManager::processThreatEvent(ThreatRefStatusChangeEvent* threatRefStatusChangeEvent)
{
    threatRefStatusChangeEvent->setThreatManager(this);     // now we can set the threat manager

    HostileReference* hostileReference = threatRefStatusChangeEvent->getReference();

    switch (threatRefStatusChangeEvent->getType())
    {
        case UEV_THREAT_REF_THREAT_CHANGE:
            if ((getCurrentVictim() == hostileReference && threatRefStatusChangeEvent->getFValue() < 0.0f) ||
                    (getCurrentVictim() != hostileReference && threatRefStatusChangeEvent->getFValue() > 0.0f))
                setDirty(true);                             // the order in the threat list might have changed
            break;
        case UEV_THREAT_REF_ONLINE_STATUS:
            if (!hostileReference->isOnline())
            {
                if (hostileReference == getCurrentVictim())
                {
                    setCurrentVictim(nullptr);
                    setDirty(true);
                }
                iThreatContainer.remove(hostileReference);
                iThreatOfflineContainer.addReference(hostileReference);
            }
            else
            {
                if (getCurrentVictim() && hostileReference->getThreat() > (1.1f * getCurrentVictim()->getThreat()))
                    setDirty(true);
                iThreatContainer.addReference(hostileReference);
                iThreatOfflineContainer.remove(hostileReference);
            }
            break;
        case UEV_THREAT_REF_REMOVE_FROM_LIST:
            if (hostileReference == getCurrentVictim())
            {
                setCurrentVictim(nullptr);
                setDirty(true);
            }
            if (hostileReference->isOnline())
                iThreatContainer.remove(hostileReference);
            else
                iThreatOfflineContainer.remove(hostileReference);
            break;
    }
}

void ThreatManager::setCurrentVictimIfCan(Unit* pVictim)
{
    if (HostileReference* pHRef = iThreatContainer.getReferenceByTarget(pVictim))
    {
        setCurrentVictim(pHRef);
    }
}

// TortoiseWoW: the answer to the TWThreat addon's request (TWT_UDTSv4 in
// party or raid chat), sent to the requester alone as an addon message in
// that chat: "TWT \tTWTv4=<row>;<row>;..." with a row
// "<name>:<tanking 0|1>:<threat>:<percent>:<in melee range 0|1>" per entry
// of the selected creature's threat list. The first `limit` entries are
// sent; a requester further down gets the first limit - 1 and its own. The
// percent is of the threat that pulls aggro (110% in melee range, 130%
// beyond), 100 for the tank. Tank mode appends "#TMTv1=" with, for each
// elite within 5 yards that attacks the requester (when there are at least
// two such creatures near), "<creature>:<guid>:<next in line>:<percent>".
// Only for elites, as on TortoiseWoW.
void ThreatManager::SendDetailedThreatSituation(Creature* creature, Player* requester, int limit, bool tankMode)
{
    if (!creature || !creature->IsInCombat() || !creature->IsElite() || !creature->IsAlive() || !creature->CanHaveThreatList())
        return;

    if (!requester || !requester->IsAlive() || !requester->GetGroup())
        return;

    ThreatManager& threatManager = creature->GetThreatManager();
    Unit* tank = threatManager.getHostileTarget();
    if (!tank || threatManager.isThreatListEmpty())
        return;

    int const tankThreat = int(std::round(threatManager.getThreat(tank)));
    if (tankThreat <= 0)
        return;

    auto percentOf = [](float threat, int aggroThreat, bool melee)
    {
        float percent = threat * 100 / (aggroThreat * (melee ? 1.1f : 1.3f));
        percent = float(int(percent * 10 + .5f)) / 10;
        return std::min(percent, 100.0f);
    };

    ThreatList const& threatList = threatManager.getThreatList();

    // The requester's place; past the end of the list it counts as the last.
    int myPos = -1;
    for (HostileReference* ref : threatList)
    {
        ++myPos;
        if (ref->getTarget() == requester)
            break;
    }

    std::string message = "TWTv4=";
    int position = -1;
    for (HostileReference* ref : threatList)
    {
        ++position;
        if (myPos < limit && position >= limit)
            continue;
        if (myPos >= limit && position > limit - 2 && position != myPos)
            continue;

        int const threat = int(std::round(ref->getThreat()));
        if (threat <= 0)
            continue;

        Unit* target = ref->getTarget();
        bool const tanking = target == tank;
        bool const melee = creature->CanReachWithMeleeAutoAttack(target);
        float const percent = tanking ? 100.0f : percentOf(float(threat), tankThreat, melee);

        message += target->GetName();
        message += ':' + std::to_string(int(tanking));
        message += ':' + std::to_string(threat);
        message += ':' + std::to_string(percent);
        message += ':' + std::to_string(int(melee));
        message += ';';
    }

    if (message.length() > 3096)
        return;
    message.pop_back(); // the last row separator, or the '=' of an empty list as on TortoiseWoW

    if (tankMode)
    {
        // The creatures that have the requester on their threat list and stand
        // within 5 yards of it.
        std::vector<Creature*> nearby;
        for (HostileReference* ref = requester->GetHostileRefManager().getFirst(); ref; ref = ref->next())
        {
            Unit* owner = ref->getSourceUnit();
            if (owner && owner->IsCreature() && owner->IsAlive() && owner->IsWithinDistInMap(requester, 5.0f))
                nearby.push_back(static_cast<Creature*>(owner));
        }

        std::vector<std::string> rows;
        if (nearby.size() >= 2)
        {
            for (Creature* nearCreature : nearby)
            {
                if (rows.size() >= 5)
                    break;

                if (!nearCreature->CanHaveThreatList() || !nearCreature->IsElite() || !nearCreature->IsInCombat())
                    continue;

                ThreatManager& nearThreat = nearCreature->GetThreatManager();
                if (nearThreat.getHostileTarget() != requester || nearThreat.isThreatListEmpty())
                    continue;

                ThreatList const& nearList = nearThreat.getThreatList();
                if (nearList.size() < 2)
                    continue;

                // The one next in line: the first that is not the requester.
                HostileReference* next = nearList.front();
                if (next->getTarget() == requester)
                    next = *std::next(nearList.begin());

                int const myThreat = int(std::round(nearThreat.getThreat(requester)));
                if (myThreat <= 0)
                    continue;

                bool const melee = nearCreature->CanReachWithMeleeAutoAttack(next->getTarget());
                rows.push_back(std::string(nearCreature->GetName()) + ':' + std::to_string(nearCreature->GetGUIDLow()) + ':' +
                               next->getTarget()->GetName() + ':' + std::to_string(percentOf(next->getThreat(), myThreat, melee)));
            }
        }

        if (rows.size() > 1)
        {
            message += "#TMTv1=";
            for (std::string const& row : rows)
                message += row + ';';
            message.pop_back();
        }
    }

    if (message.length() > 3096)
        return;

    WorldPacket data;
    ChatHandler::BuildChatPacket(data, requester->GetGroup()->isRaidGroup() ? CHAT_MSG_RAID : CHAT_MSG_PARTY,
                                 ("TWT \t" + message).c_str(), LANG_ADDON, requester->GetChatTag(),
                                 requester->GetObjectGuid(), requester->GetName());
    requester->GetSession()->SendPacket(&data);
}
