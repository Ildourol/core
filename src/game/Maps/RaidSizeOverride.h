/*
 * Raid size override registry.
 *
 * Lets selected raid maps run with a smaller roster cap, scaled creature
 * health, and adjusted per-encounter target/threshold counts. With nothing
 * registered every query is a no-op, so default raid behaviour is unchanged.
 */

#ifndef _RAIDSIZEOVERRIDE_H
#define _RAIDSIZEOVERRIDE_H

#include "Common.h"

#include <unordered_map>

class Map;
class Creature;

class RaidSizeOverride
{
    public:
        struct Entry
        {
            uint32 originalMaxPlayers;
            uint32 maxPlayers;
            float healthMultiplier;
        };

        static RaidSizeOverride& Instance();

        void LoadFromConfig();
        void Register(uint32 mapId, uint32 originalMaxPlayers, uint32 maxPlayers, float healthMultiplier);
        void Clear();

        Entry const* Find(uint32 mapId) const;
        bool IsReduced(uint32 mapId) const { return Find(mapId) != nullptr; }
        bool IsReduced(Map const* map) const;

        uint32 ScaleCreatureHealth(Creature const* creature, uint32 health) const;

        template <class T>
        T Pick(Map const* map, T originalValue, T reducedValue) const
        {
            return IsReduced(map) ? reducedValue : originalValue;
        }

    private:
        RaidSizeOverride() = default;
        std::unordered_map<uint32, Entry> m_entries;
};

#define sRaidSizeOverride RaidSizeOverride::Instance()

#endif
