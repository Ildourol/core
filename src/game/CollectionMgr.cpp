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

#include "CollectionMgr.h"
#include "Database/DatabaseEnv.h"
#include "Log.h"
#include "ObjectMgr.h"
#include "SpellMgr.h"
#include <memory>

CollectionMgr sCollectionMgr;

void CollectionMgr::Load()
{
    static char const* const tables[MAX_COLLECTION_TYPE] = { "collection_mount", "collection_pet", "collection_toy" };

    for (uint32 type = 0; type < MAX_COLLECTION_TYPE; ++type)
    {
        m_spells[type].clear();

        std::unique_ptr<QueryResult> result(WorldDatabase.PQuery("SELECT `itemId`, `spellId` FROM `%s`", tables[type]));
        if (!result)
        {
            sLog.Out(LOG_BASIC, LOG_LVL_MINIMAL, ">> Loaded 0 items from `%s`", tables[type]);
            continue;
        }

        do
        {
            Field* fields = result->Fetch();
            uint32 const itemId = fields[0].GetUInt32();
            uint32 const spellId = fields[1].GetUInt32();

            if (!sObjectMgr.GetItemPrototype(itemId))
            {
                sLog.Out(LOG_DBERROR, LOG_LVL_MINIMAL, "Table `%s` has nonexistent item %u, ignoring.", tables[type], itemId);
                continue;
            }
            if (!sSpellMgr.GetSpellEntry(spellId))
            {
                sLog.Out(LOG_DBERROR, LOG_LVL_MINIMAL, "Table `%s` has item %u with nonexistent spell %u, ignoring.", tables[type], itemId, spellId);
                continue;
            }

            m_spells[type][itemId] = spellId;
        }
        while (result->NextRow());

        sLog.Out(LOG_BASIC, LOG_LVL_MINIMAL, ">> Loaded %u items from `%s`", uint32(m_spells[type].size()), tables[type]);
    }
}

uint32 CollectionMgr::GetSpellId(CollectionType type, uint32 itemId) const
{
    if (type >= MAX_COLLECTION_TYPE)
        return 0;
    auto itr = m_spells[type].find(itemId);
    return itr != m_spells[type].end() ? itr->second : 0;
}
