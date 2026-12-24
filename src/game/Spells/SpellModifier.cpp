/*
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

#include "SpellModifier.h"
#include "SpellAuras.h"
#include "SpellEntry.h"
#include "SpellMgr.h"

SpellModifier::SpellModifier(SpellModOp _op, SpellModType _type, int32 _value, SpellEntry const* spellEntry, SpellEffectIndex eff, int16 _charges /*= 0*/) :
    op(_op), type(_type), charges(_charges), value(_value), spellId(spellEntry->Id), ownerAura(nullptr)
{
    mask = sSpellMgr.GetSpellAffectMask(spellEntry->Id, eff);
}

SpellModifier::SpellModifier(SpellModOp _op, SpellModType _type, int32 _value, Aura* aura, int16 _charges /*= 0*/) :
    op(_op), type(_type), charges(_charges), value(_value), spellId(aura->GetId()), ownerAura(aura)
{
    mask = sSpellMgr.GetSpellAffectMask(aura->GetId(), aura->GetEffIndex());
}

bool SpellModifier::IsAffectedOnSpell(SpellEntry const* spell) const
{
    SpellEntry const* affect_spell = sSpellMgr.GetSpellEntry(spellId);
    if (!affect_spell)
        return false;

    // Cenarion Regalia covers the Balance skill line, including abilities
    // such as Cyclone which have no druid family mask.
    if (spellId == 52323 && op == SPELLMOD_COST)
    {
        if (spell->powerType != POWER_MANA)
            return false;

        SkillLineAbilityMapBounds bounds = sSpellMgr.GetSkillLineAbilityMapBoundsBySpellId(spell->Id);
        for (auto itr = bounds.first; itr != bounds.second; ++itr)
            if (itr->second->skillId == SKILL_BALANCE)
                return true;

        return false;
    }

    // Swipe shares the Maul family flag, but only Swipe gains a target.
    if (spellId == 52693 && op == SPELLMOD_JUMP_TARGETS)
        return spell->IsFitToFamily<SPELLFAMILY_DRUID, CF_DRUID_MAUL_SWIPE>() && spell->SpellIconID == 1562;

    // The Improved Attacks buff covers the three named attacks, not Pounce's bleed.
    if (spellId == 52359)
        return spell->IsFitToFamily<SPELLFAMILY_DRUID, CF_DRUID_RAKE_CLAW, CF_DRUID_SHRED>() &&
            (spell->SpellIconID == 494 || spell->SpellIconID == 262 || spell->SpellIconID == 147);

    // Earthshatterer's Garb speeds up the periodic trigger of Magma Totem,
    // which belongs to the generic spell family in the original data.
    if (spellId == 51887 && op == SPELLMOD_ACTIVATION_TIME)
        return spell->Id == 8188 || spell->Id == 10582 || spell->Id == 10583 || spell->Id == 10584;

    if (affect_spell->SpellFamilyName != spell->SpellFamilyName)
        return false;

    // Lifeforce reduces the mana cost of the next spell, never a health cost.
    if (spellId == 52608 && op == SPELLMOD_COST && spell->powerType != POWER_MANA)
        return false;

    // The last two Steady Shot entries have no family mask in the client data.
    // Include them only for the two set modifiers that explicitly cover Steady Shot.
    if (((spellId == 52684 && op == SPELLMOD_CRITICAL_CHANCE) || (spellId == 28751 && op == SPELLMOD_COST)) &&
        (spell->Id == 45972 || spell->Id == 45974))
        return true;

    // Emblems of Veiled Shadows only reduces the cost of Slice and Dice.
    // Flourish shares its family flag but is not affected by this set bonus.
    if (spellId == 26114 && op == SPELLMOD_COST)
        return spell->Id == 5171 || spell->Id == 6774;

    // Rift Feedback covers direct damage aimed at one explicit unit.
    // An area spell remains ineligible even if it happens to hit one target.
    if (spellId == 52590 && op == SPELLMOD_DAMAGE)
    {
        if (spell->IsAreaOfEffectSpell())
            return false;

        // Arcane Missiles is a single-target channel whose damage is dealt
        // by separate periodic trigger spells.
        if (spell->IsChanneledSpell())
            return spell->IsFitToFamilyMask<CF_MAGE_ARCANE_MISSILES_CHANNEL>();

        if (!spell->IsDirectDamageSpell())
            return false;

        for (uint32 i = 0; i < MAX_EFFECT_INDEX; ++i)
        {
            if (!Spells::IsDirectDamageEffect(spell->Effect[i]))
                continue;

            if ((spell->EffectImplicitTargetA[i] != TARGET_UNIT_ENEMY && spell->EffectImplicitTargetA[i] != TARGET_UNIT) ||
                spell->EffectImplicitTargetB[i] != TARGET_NONE || spell->EffectChainTarget[i] > 1)
                return false;
        }

        return true;
    }

    // TortoiseWoW: Arcane Potency's critical damage bonus covers every arcane spell of the mage
    if (op == SPELLMOD_CRIT_DAMAGE_BONUS && spell->SpellFamilyName == SPELLFAMILY_MAGE &&
        affect_spell->SpellIconID == 1708 && spell->School == SPELL_SCHOOL_ARCANE)
        return true;

    // TortoiseWoW: Armor of the Dreadnought covers warrior abilities even without a family mask
    if (op == SPELLMOD_CRIT_DAMAGE_BONUS && affect_spell->Id == 53207 &&
        spell->SpellFamilyName == SPELLFAMILY_WARRIOR)
        return true;

    return spell->IsFitToFamilyMask(mask);
}

uint64 SpellModifier::GetClientMask() const
{
    if (!ownerAura || ownerAura->GetSpellProto()->SpellFamilyName != SPELLFAMILY_PRIEST ||
        !(mask & PRIEST_SET_FAMILY_MASK))
        return mask;

    // The client uses its original spell families for prediction. Keep the
    // previous 5875 masks for these effects while using the new masks server-side.
    switch (spellId)
    {
        case 24482: // Improved Smite and Holy Fire
        case 52966: // Oracle's Insight
        case 52978: // Light Infusion
            return 1048704;
        case 51772: // Improved Mind Flay
        case 52699: // Improved Pain Spike
        case 52898: // Uncoiled Shadows
            return 8388608;
        case 51776: // Vampiric Embrace Duration Bonus
        case 52895: // Qiraji Deterioration
            return 4;
        case 52887: // Flickering Light
            return 128;
        case 52889: // Improved Holy Fire
            return 1048576;
        case 52939: // Blessed Wildfire
            return 5242880;
        default:
            return mask;
    }
}
