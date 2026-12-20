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
    // False if affect_spell == nullptr or spellFamily not equal
    if (!affect_spell || affect_spell->SpellFamilyName != spell->SpellFamilyName)
        return false;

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
