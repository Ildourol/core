/*
 * Copyright (C) 2005-2011 MaNGOS <http://getmangos.com/>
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

#ifndef _MOVE_MAP_H
#define _MOVE_MAP_H


#include "Platform/CompilerDefs.h"
#include "Platform/Define.h"
#include <unordered_map>
#include <set>
#include <atomic>
#include <memory>
#include <utility>

#include "Detour/Include/DetourAlloc.h"
#include "Detour/Include/DetourNavMesh.h"
#include "Detour/Include/DetourNavMeshQuery.h"

#include <thread>
#include "nonstd/shared_mutex.hpp"

//  memory management
inline void* dtCustomAlloc(size_t size, dtAllocHint /*hint*/)
{
    return (void*)new unsigned char[size];
}

inline void dtCustomFree(void* ptr)
{
    delete [] (unsigned char*)ptr;
}

//  move map related classes
namespace MMAP
{
    typedef std::unordered_map<uint32, dtTileRef> MMapTileSet;
    typedef std::unordered_map<std::thread::id, dtNavMeshQuery*> NavMeshQuerySet;

    // dummy struct to hold map's mmap data
    struct MMapData
    {
        MMapData(dtNavMesh* mesh) : navMesh(mesh) {}
        ~MMapData()
        {
            for (const auto& itr : navMeshQueries)
                dtFreeNavMeshQuery(itr.second);

            if (navMesh)
                dtFreeNavMesh(navMesh);
        }

        // Returns the calling thread's query for this navmesh, creating it if needed.
        dtNavMeshQuery const* GetQuery(uint32 id, bool isModel);

        dtNavMesh* navMesh;

        // we have to use single dtNavMeshQuery for every instance, since those are not thread safe
        NavMeshQuerySet navMeshQueries;     // threadId to query
        nonstd::shared_mutex navMeshQueries_lock;
        MMapTileSet mmapLoadedTiles;        // maps [map grid coords] to [dtTile]
        std::mutex tilesLoading_lock;

        // Serializes tile add/remove against active Detour readers.
        nonstd::shared_mutex navMesh_lock;
    };

    // Pins MMapData and holds a thread-reentrant read lock on its navmesh.
    // Nested acquisitions on the same thread for the same MMapData do not lock again,
    // so a queued writer cannot deadlock a reentrant reader.
    class NavMeshReadGuard
    {
        public:
            NavMeshReadGuard();
            ~NavMeshReadGuard();

            NavMeshReadGuard(NavMeshReadGuard&& other) noexcept;
            NavMeshReadGuard& operator=(NavMeshReadGuard&& other) noexcept;

            NavMeshReadGuard(NavMeshReadGuard const&) = delete;
            NavMeshReadGuard& operator=(NavMeshReadGuard const&) = delete;

            bool IsValid() const { return m_data != nullptr; }
            explicit operator bool() const { return m_data != nullptr; }

            dtNavMesh const* GetNavMesh() const { return m_data ? m_data->navMesh : nullptr; }
            dtNavMeshQuery const* GetQuery() const;
            dtNavMeshQuery const* GetNavMeshQuery() const { return GetQuery(); }

            void Reset();

        private:
            friend class MMapManager;
            NavMeshReadGuard(std::shared_ptr<MMapData> data, uint32 id, bool isModel);

            std::shared_ptr<MMapData> m_data;
            bool m_reentered;
            uint32 m_id;
            bool m_isModel;
    };

    // Exclusive lock for tile add/remove against active navmesh readers.
    class NavMeshWriteGuard
    {
        public:
            explicit NavMeshWriteGuard(std::shared_ptr<MMapData> const& data);
            ~NavMeshWriteGuard();

            NavMeshWriteGuard(NavMeshWriteGuard const&) = delete;
            NavMeshWriteGuard& operator=(NavMeshWriteGuard const&) = delete;

        private:
            std::shared_ptr<MMapData> m_data;
    };

    typedef std::unordered_map<uint32, std::shared_ptr<MMapData>> MMapDataSet;

    // singelton class
    // holds all all access to mmap loading unloading and meshes
    class MMapManager
    {
        public:
            MMapManager() : loadedTiles(0) {}
            ~MMapManager();

            bool loadMap(uint32 mapId, int32 x, int32 y);
            bool loadGameObject(uint32 displayId);
            void loadAllGameObjectModels(std::set<uint32> const& displayIds);
            bool unloadMap(uint32 mapId, int32 x, int32 y);
            bool unloadMap(uint32 mapId);
            bool unloadMapInstance(uint32 mapId, std::thread::id instanceId);

            // The returned [dtNavMeshQuery const*] is NOT threadsafe
            // Returns a NavMeshQuery valid for current thread only.
            // Callers that use the returned pointer across Detour calls should
            // hold a NavMeshReadGuard (AcquireNavMeshRead/AcquireModelNavMeshRead).
            dtNavMeshQuery const* GetNavMeshQuery(uint32 mapId);
            dtNavMeshQuery const* GetModelNavMeshQuery(uint32 displayId);
            dtNavMesh const* GetNavMesh(uint32 mapId);
            dtNavMesh const* GetGONavMesh(uint32 displayId);

            NavMeshReadGuard AcquireNavMeshRead(uint32 mapId);
            NavMeshReadGuard AcquireModelNavMeshRead(uint32 displayId);

            uint32 getLoadedTilesCount() const { return loadedTiles.load(); }
            uint32 getLoadedMapsCount() const { std::shared_lock<nonstd::shared_mutex> lock(loadedMMaps_lock); return loadedMMaps.size(); }
        private:
            bool loadMapData(uint32 mapId);
            static uint32 packTileID(int32 x, int32 y);

            MMapDataSet loadedMMaps;
            mutable nonstd::shared_mutex loadedMMaps_lock;
            MMapDataSet loadedModels;

            std::atomic<uint32> loadedTiles;
            mutable std::mutex lockForModels;
    };

    // static class
    // holds all mmap global data
    // access point to MMapManager singelton
    class MMapFactory
    {
        public:
            static MMapManager* createOrGetMMapManager();
            static void clear();
    };
}

#endif  // _MOVE_MAP_H
