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

#include "Log.h"
#include "World.h"
#include "VMapFactory.h"
#include "MoveMap.h"
#include "MoveMapSharedDefines.h"
#include "Errors.h"
#include "Util.h"
#include <utility>

namespace MMAP
{
// ######################## MMapFactory ########################
// Size of the A* node pool of each navmesh query. Long paths through dense
// meshes (across Stormwind) need more than 2048 nodes and came back partial.
static constexpr int NAVMESH_QUERY_MAX_NODES = 8192;

// our global singelton copy
MMapManager *g_MMapManager = nullptr;

// Per-thread recursion depth for NavMeshReadGuard, keyed by MMapData pointer.
static thread_local std::unordered_map<MMapData const*, uint32> g_navMeshReadDepth;

static bool IsCurrentThreadHoldingNavMeshRead(MMapData const* data = nullptr)
{
    if (!data)
        return !g_navMeshReadDepth.empty();

    std::unordered_map<MMapData const*, uint32>::const_iterator it = g_navMeshReadDepth.find(data);
    return it != g_navMeshReadDepth.end() && it->second > 0;
}

MMapManager* MMapFactory::createOrGetMMapManager()
{
    if (g_MMapManager == nullptr)
        g_MMapManager = new MMapManager();

    return g_MMapManager;
}

void MMapFactory::clear()
{
    if (g_MMapManager)
    {
        delete g_MMapManager;
        g_MMapManager = nullptr;
    }
}

// ######################## MMapData ########################
dtNavMeshQuery const* MMapData::GetQuery(uint32 id, bool isModel)
{
    std::thread::id tid = std::this_thread::get_id();
    {
        std::shared_lock<nonstd::shared_mutex> lock(navMeshQueries_lock);
        NavMeshQuerySet::const_iterator it = navMeshQueries.find(tid);
        if (it != navMeshQueries.end())
            return it->second;
    }

    std::unique_lock<nonstd::shared_mutex> ulock(navMeshQueries_lock);
    NavMeshQuerySet::iterator it = navMeshQueries.find(tid);
    if (it != navMeshQueries.end())
        return it->second;

    // allocate mesh query
    dtNavMeshQuery* navMeshQuery = dtAllocNavMeshQuery();
    MANGOS_ASSERT(navMeshQuery);
    dtStatus dtResult = navMeshQuery->init(navMesh, NAVMESH_QUERY_MAX_NODES);
    if (dtStatusFailed(dtResult))
    {
        ulock.unlock();
        dtFreeNavMeshQuery(navMeshQuery);
        if (isModel)
            sLog.Out(LOG_BASIC, LOG_LVL_ERROR, "MMAP:GetModelNavMeshQuery: Failed to initialize dtNavMeshQuery for displayid %03u tid %u", id, tid);
        else
            sLog.Out(LOG_BASIC, LOG_LVL_ERROR, "MMAP:GetNavMeshQuery: Failed to initialize dtNavMeshQuery for mapId %03u thread %u", id, tid);
        return nullptr;
    }

    if (isModel)
        sLog.Out(LOG_BASIC, LOG_LVL_DETAIL, "MMAP:GetModelNavMeshQuery: created dtNavMeshQuery for displayid %03u tid %u", id, tid);
    else
        sLog.Out(LOG_BASIC, LOG_LVL_DETAIL, "MMAP:GetNavMeshQuery: created dtNavMeshQuery for mapId %03u thread %u", id, tid);

    navMeshQueries.insert(std::pair<std::thread::id, dtNavMeshQuery*>(tid, navMeshQuery));
    return navMeshQuery;
}

// ######################## NavMeshReadGuard / NavMeshWriteGuard ########################
NavMeshReadGuard::NavMeshReadGuard()
    : m_reentered(false), m_id(0), m_isModel(false)
{
}

NavMeshReadGuard::NavMeshReadGuard(std::shared_ptr<MMapData> data, uint32 id, bool isModel)
    : m_data(std::move(data)), m_reentered(false), m_id(id), m_isModel(isModel)
{
    if (!m_data)
        return;

    std::unordered_map<MMapData const*, uint32>::iterator it = g_navMeshReadDepth.find(m_data.get());
    if (it != g_navMeshReadDepth.end() && it->second > 0)
    {
        ++it->second;
        m_reentered = true;
    }
    else
    {
        m_data->navMesh_lock.lock_shared();
        g_navMeshReadDepth[m_data.get()] = 1;
    }
}

NavMeshReadGuard::~NavMeshReadGuard()
{
    Reset();
}

NavMeshReadGuard::NavMeshReadGuard(NavMeshReadGuard&& other) noexcept
    : m_data(std::move(other.m_data)), m_reentered(other.m_reentered), m_id(other.m_id), m_isModel(other.m_isModel)
{
    other.m_reentered = false;
}

NavMeshReadGuard& NavMeshReadGuard::operator=(NavMeshReadGuard&& other) noexcept
{
    if (this != &other)
    {
        Reset();
        m_data = std::move(other.m_data);
        m_reentered = other.m_reentered;
        m_id = other.m_id;
        m_isModel = other.m_isModel;
        other.m_reentered = false;
    }
    return *this;
}

dtNavMeshQuery const* NavMeshReadGuard::GetQuery() const
{
    if (!m_data)
        return nullptr;
    return m_data->GetQuery(m_id, m_isModel);
}

void NavMeshReadGuard::Reset()
{
    if (!m_data)
        return;

    std::unordered_map<MMapData const*, uint32>::iterator it = g_navMeshReadDepth.find(m_data.get());
    if (it != g_navMeshReadDepth.end())
    {
        if (--it->second == 0)
            g_navMeshReadDepth.erase(it);
    }

    if (!m_reentered)
        m_data->navMesh_lock.unlock_shared();

    m_data.reset();
    m_reentered = false;
}

NavMeshWriteGuard::NavMeshWriteGuard(std::shared_ptr<MMapData> const& data) : m_data(data)
{
    if (m_data)
        m_data->navMesh_lock.lock();
}

NavMeshWriteGuard::~NavMeshWriteGuard()
{
    if (m_data)
        m_data->navMesh_lock.unlock();
}

// ######################## MMapManager ########################
MMapManager::~MMapManager()
{
    loadedMMaps.clear();
    loadedModels.clear();

    // by now we should not have maps loaded
    // if we had, tiles in MMapData->mmapLoadedTiles, their actual data is lost!
}

bool MMapManager::loadMapData(uint32 mapId)
{
    std::shared_lock<nonstd::shared_mutex> rlock(loadedMMaps_lock);
    // we already have this map loaded?
    if (loadedMMaps.find(mapId) != loadedMMaps.end())
    {
        return true;
    }
    rlock.unlock();

    if (!sWorld.getConfig(CONFIG_BOOL_MMAP_ENABLED))
        return false;

    // load and init dtNavMesh - read parameters from file
    uint32 pathLen = sWorld.GetDataPath().length() + strlen("mmaps/%03i.mmap") + 1;
    char *fileName = new char[pathLen];
    snprintf(fileName, pathLen, (sWorld.GetDataPath() + "mmaps/%03i.mmap").c_str(), mapId);

    FILE* file = fopen(fileName, "rb");
    if (!file)
    {
        sLog.Out(LOG_BASIC, LOG_LVL_DEBUG, "MMAP:loadMapData: Error: Could not open mmap file '%s'", fileName);
        delete [] fileName;
        return false;
    }

    dtNavMeshParams params;
    IgnoreResult(fread(&params, sizeof(dtNavMeshParams), 1, file));
    fclose(file);

    dtNavMesh* mesh = dtAllocNavMesh();
    MANGOS_ASSERT(mesh);
    dtStatus dtResult = mesh->init(&params);
    if (dtStatusFailed(dtResult))
    {
        dtFreeNavMesh(mesh);
        sLog.Out(LOG_BASIC, LOG_LVL_ERROR, "MMAP:loadMapData: Failed to initialize dtNavMesh for mmap %03u from file %s with %u tiles. Result 0x%x.", mapId, fileName, params.maxTiles, dtResult);
        delete [] fileName;
        return false;
    }

    delete [] fileName;

    sLog.Out(LOG_BASIC, LOG_LVL_DETAIL, "MMAP:loadMapData: Loaded %03i.mmap", mapId);

    // store inside our map list
    std::shared_ptr<MMapData> mmap_data = std::make_shared<MMapData>(mesh);
    mmap_data->mmapLoadedTiles.clear();

    std::unique_lock<nonstd::shared_mutex> wlock(loadedMMaps_lock);
    if (loadedMMaps.find(mapId) == loadedMMaps.end())
        loadedMMaps.emplace(mapId, mmap_data);

    return true;
}

uint32 MMapManager::packTileID(int32 x, int32 y)
{
    return uint32(x << 16 | y);
}

bool MMapManager::loadMap(uint32 mapId, int32 x, int32 y)
{
    // make sure the mmap is loaded and ready to load tiles
    if (!loadMapData(mapId))
        return false;

    // get this mmap data
    std::shared_ptr<MMapData> mmap;
    {
        std::shared_lock<nonstd::shared_mutex> rlock(loadedMMaps_lock);
        MMapDataSet::const_iterator it = loadedMMaps.find(mapId);
        if (it == loadedMMaps.end())
            return false;
        mmap = it->second;
    }
    MANGOS_ASSERT(mmap->navMesh);

    // A lazy terrain load can run inside an active query on this thread; do not
    // try to take the navmesh write lock while this thread holds a read guard.
    if (IsCurrentThreadHoldingNavMeshRead())
    {
        sLog.Out(LOG_BASIC, LOG_LVL_DEBUG, "MMAP:loadMap: Skipping %03u%02i%02i tile load while navmesh read lock is held", mapId, y, x);
        return false;
    }

    // check if we already have this tile loaded
    uint32 packedGridPos = packTileID(x, y);
    std::unique_lock<std::mutex> wlock(mmap->tilesLoading_lock);
    if (mmap->mmapLoadedTiles.find(packedGridPos) != mmap->mmapLoadedTiles.end())
        return false;

    // load this tile :: mmaps/MMMYYXX.mmtile
    uint32 pathLen = sWorld.GetDataPath().length() + strlen("mmaps/%03i%02i%02i.mmtile") + 1;
    char *fileName = new char[pathLen];
    snprintf(fileName, pathLen, (sWorld.GetDataPath() + "mmaps/%03i%02i%02i.mmtile").c_str(), mapId, y, x);

    FILE* file = fopen(fileName, "rb");
    if (!file)
    {
        //mmaps not generated on every tile. But it's often generating, where vmap placed (most of the time)
        if (VMAP::VMapFactory::createOrGetVMapManager()->existsMap((sWorld.GetDataPath() + "vmaps").c_str(), mapId, x, y))
        {
            sLog.Out(LOG_BASIC, LOG_LVL_DEBUG, "MMAP:loadMap: Could not open mmtile file '%s' and vmap is exist in this tile", fileName);
        }
        delete [] fileName;
        return false;
    }
    delete [] fileName;

    // read header
    MmapTileHeader fileHeader;
    IgnoreResult(fread(&fileHeader, sizeof(MmapTileHeader), 1, file));

    if (fileHeader.mmapMagic != MMAP_MAGIC)
    {
        sLog.Out(LOG_BASIC, LOG_LVL_ERROR, "MMAP:loadMap: Bad header in mmap %03u%02i%02i.mmtile", mapId, y, x);
        fclose(file);
        return false;
    }

    if (fileHeader.mmapVersion != MMAP_VERSION)
    {
        sLog.Out(LOG_BASIC, LOG_LVL_ERROR, "MMAP:loadMap: %03u%02i%02i.mmtile was built with generator v%i, expected v%i",
                      mapId, y, x, fileHeader.mmapVersion, MMAP_VERSION);
        fclose(file);
        return false;
    }

    unsigned char* data = (unsigned char*)dtAlloc(fileHeader.size, DT_ALLOC_PERM);
    if (!data)
    {
        sLog.Out(LOG_BASIC, LOG_LVL_ERROR, "MMAP:loadMap: Failed to load mmap %03u%02i%02i.mmtile", mapId, y, x);
        fclose(file);
        return false;
    }

    size_t result = fread(data, fileHeader.size, 1, file);
    if (!result)
    {
        sLog.Out(LOG_BASIC, LOG_LVL_ERROR, "MMAP:loadMap: Bad header or data in mmap %03u%02i%02i.mmtile", mapId, y, x);
        dtFree(data);
        fclose(file);
        return false;
    }

    fclose(file);

    //dtMeshHeader* header = (dtMeshHeader*)data;
    dtTileRef tileRef = 0;

    // memory allocated for data is now managed by detour, and will be deallocated when the tile is removed
    dtStatus dResult;
    {
        NavMeshWriteGuard writeGuard(mmap);
        dResult = mmap->navMesh->addTile(data, fileHeader.size, DT_TILE_FREE_DATA, 0, &tileRef);
    }
    if (dtStatusSucceed(dResult))
    {
        mmap->mmapLoadedTiles.insert(std::pair<uint32, dtTileRef>(packedGridPos, tileRef));
        ++loadedTiles;
        return true;
    }
    else
    {
        sLog.Out(LOG_BASIC, LOG_LVL_ERROR, "MMAP:loadMap: Could not load %03u%02i%02i.mmtile into navmesh [result 0x%x]", mapId, y, x, dResult);
        dtFree(data);
        return false;
    }

    return false;
}

bool MMapManager::unloadMap(uint32 mapId, int32 x, int32 y)
{
    std::shared_ptr<MMapData> mmap;
    {
        std::shared_lock<nonstd::shared_mutex> lock(loadedMMaps_lock);
        MMapDataSet::const_iterator it = loadedMMaps.find(mapId);
        if (it == loadedMMaps.end())
        {
            // file may not exist, therefore not loaded
            sLog.Out(LOG_BASIC, LOG_LVL_DEBUG, "MMAP:unloadMap: Asked to unload not loaded navmesh map. %03u%02i%02i.mmtile", mapId, y, x);
            return false;
        }
        mmap = it->second;
    }

    if (IsCurrentThreadHoldingNavMeshRead())
    {
        sLog.Out(LOG_BASIC, LOG_LVL_DEBUG, "MMAP:unloadMap: Skipping %03u%02i%02i tile unload while navmesh read lock is held", mapId, y, x);
        return false;
    }

    std::lock_guard<std::mutex> tileLock(mmap->tilesLoading_lock);

    // check if we have this tile loaded
    uint32 packedGridPos = packTileID(x, y);
    MMapTileSet::iterator tileIt = mmap->mmapLoadedTiles.find(packedGridPos);
    if (tileIt == mmap->mmapLoadedTiles.end())
    {
        // file may not exist, therefore not loaded
        sLog.Out(LOG_BASIC, LOG_LVL_DEBUG, "MMAP:unloadMap: Asked to unload not loaded navmesh tile. %03u%02i%02i.mmtile", mapId, y, x);
        return false;
    }

    dtTileRef tileRef = tileIt->second;

    // unload, and mark as non loaded
    dtStatus dtResult;
    {
        NavMeshWriteGuard writeGuard(mmap);
        dtResult = mmap->navMesh->removeTile(tileRef, nullptr, nullptr);
    }
    if (dtStatusFailed(dtResult))
    {
        // this is technically a memory leak
        // if the grid is later reloaded, dtNavMesh::addTile will return error but no extra memory is used
        // we cannot recover from this error - assert out
        sLog.Out(LOG_BASIC, LOG_LVL_ERROR, "MMAP:unloadMap: Could not unload %03u%02i%02i.mmtile from navmesh", mapId, y, x);
        MANGOS_ASSERT(false);
    }
    else
    {
        mmap->mmapLoadedTiles.erase(tileIt);
        --loadedTiles;
        return true;
    }

    return false;
}

bool MMapManager::unloadMap(uint32 mapId)
{
    std::shared_ptr<MMapData> mmap;
    {
        std::unique_lock<nonstd::shared_mutex> lock(loadedMMaps_lock);
        MMapDataSet::iterator mapIt = loadedMMaps.find(mapId);
        if (mapIt == loadedMMaps.end())
        {
            // file may not exist, therefore not loaded
            sLog.Out(LOG_BASIC, LOG_LVL_DEBUG, "MMAP:unloadMap: Asked to unload not loaded navmesh map %03u", mapId);
            return false;
        }

        if (IsCurrentThreadHoldingNavMeshRead())
        {
            sLog.Out(LOG_BASIC, LOG_LVL_DEBUG, "MMAP:unloadMap: Skipping unload %03u while navmesh read lock is held", mapId);
            return false;
        }

        mmap = mapIt->second;
        loadedMMaps.erase(mapIt);
    }

    // unload all tiles from given map
    {
        std::lock_guard<std::mutex> tileLock(mmap->tilesLoading_lock);
        NavMeshWriteGuard writeGuard(mmap);
        for (MMapTileSet::iterator i = mmap->mmapLoadedTiles.begin(); i != mmap->mmapLoadedTiles.end(); ++i)
        {
            uint32 x = (i->first >> 16);
            uint32 y = (i->first & 0x0000FFFF);
            dtStatus dtResult = mmap->navMesh->removeTile(i->second, nullptr, nullptr);
            if (dtStatusFailed(dtResult))
                sLog.Out(LOG_BASIC, LOG_LVL_ERROR, "MMAP:unloadMap: Could not unload %03u%02i%02i.mmtile from navmesh", mapId, y, x);
            else
                --loadedTiles;
        }
    }

    // Release the last reference only after all locks above are gone.
    mmap.reset();
    sLog.Out(LOG_BASIC, LOG_LVL_DETAIL, "MMAP:unloadMap: Unloaded %03i.mmap", mapId);

    return true;
}

bool MMapManager::unloadMapInstance(uint32 mapId, std::thread::id instanceId)
{
    std::shared_ptr<MMapData> mmap;
    {
        std::shared_lock<nonstd::shared_mutex> lock(loadedMMaps_lock);
        MMapDataSet::const_iterator it = loadedMMaps.find(mapId);
        if (it == loadedMMaps.end())
        {
            // may not exist, therefore not loaded
            sLog.Out(LOG_BASIC, LOG_LVL_DEBUG, "MMAP:unloadMapInstance: Asked to unload not loaded navmesh map %03u", mapId);
            return false;
        }
        mmap = it->second;
    }

    std::unique_lock<nonstd::shared_mutex> qlock(mmap->navMeshQueries_lock);
    NavMeshQuerySet::iterator qIt = mmap->navMeshQueries.find(instanceId);
    if (qIt == mmap->navMeshQueries.end())
    {
        sLog.Out(LOG_BASIC, LOG_LVL_DEBUG, "MMAP:unloadMapInstance: Asked to unload not loaded dtNavMeshQuery mapId %03u instanceId %u", mapId, instanceId);
        return false;
    }

    dtNavMeshQuery* query = qIt->second;

    dtFreeNavMeshQuery(query);
    mmap->navMeshQueries.erase(qIt);
    sLog.Out(LOG_BASIC, LOG_LVL_DETAIL, "MMAP:unloadMapInstance: Unloaded mapId %03u instanceId %u", mapId, instanceId);

    return true;
}

dtNavMesh const* MMapManager::GetNavMesh(uint32 mapId)
{
    std::shared_lock<nonstd::shared_mutex> lock(loadedMMaps_lock);
    MMapDataSet::const_iterator it = loadedMMaps.find(mapId);
    if (it == loadedMMaps.end())
        return nullptr;

    return it->second->navMesh;
}

dtNavMesh const* MMapManager::GetGONavMesh(uint32 mapId)
{
    std::lock_guard<std::mutex> lock(lockForModels);
    MMapDataSet::const_iterator it = loadedModels.find(mapId);
    if (it == loadedModels.end())
        return nullptr;

    return it->second->navMesh;
}

NavMeshReadGuard MMapManager::AcquireNavMeshRead(uint32 mapId)
{
    std::shared_lock<nonstd::shared_mutex> lock(loadedMMaps_lock);
    MMapDataSet::const_iterator it = loadedMMaps.find(mapId);
    if (it == loadedMMaps.end())
        return NavMeshReadGuard();

    return NavMeshReadGuard(it->second, mapId, false);
}

NavMeshReadGuard MMapManager::AcquireModelNavMeshRead(uint32 displayId)
{
    std::lock_guard<std::mutex> lock(lockForModels);
    MMapDataSet::const_iterator it = loadedModels.find(displayId);
    if (it == loadedModels.end())
        return NavMeshReadGuard();

    return NavMeshReadGuard(it->second, displayId, true);
}

dtNavMeshQuery const* MMapManager::GetNavMeshQuery(uint32 mapId)
{
    std::shared_ptr<MMapData> mmap;
    {
        std::shared_lock<nonstd::shared_mutex> mapLock(loadedMMaps_lock);
        MMapDataSet::const_iterator mapIt = loadedMMaps.find(mapId);
        if (mapIt == loadedMMaps.end())
            return nullptr;
        mmap = mapIt->second;
    }

    return mmap->GetQuery(mapId, false);
}

void MMapManager::loadAllGameObjectModels(std::set<uint32> const& displayIds)
{
    for (uint32 displayId : displayIds)
        loadGameObject(displayId);
}

bool MMapManager::loadGameObject(uint32 displayId)
{
    // we already have this map loaded?
    {
        std::lock_guard<std::mutex> g(lockForModels);
        if (loadedModels.find(displayId) != loadedModels.end())
            return true;
    }

    // load and init dtNavMesh - read parameters from file
    uint32 pathLen = sWorld.GetDataPath().length() + strlen("mmaps/go%04i.mmtile") + 1;
    char *fileName = new char[pathLen];
    snprintf(fileName, pathLen, (sWorld.GetDataPath() + "mmaps/go%04i.mmtile").c_str(), displayId);

    FILE* file = fopen(fileName, "rb");
    if (!file)
    {
        snprintf(fileName, pathLen, (sWorld.GetDataPath() + "mmaps/go%04i.mmap").c_str(), displayId);
        file = fopen(fileName, "rb");
    }
    if (!file)
    {
        sLog.Out(LOG_BASIC, LOG_LVL_DEBUG, "MMAP:loadGameObject: Error: Could not open mmap file %s", fileName);
        delete [] fileName;
        return false;
    }

    MmapTileHeader fileHeader;
    IgnoreResult(fread(&fileHeader, sizeof(MmapTileHeader), 1, file));

    if (fileHeader.mmapMagic != MMAP_MAGIC)
    {
        sLog.Out(LOG_BASIC, LOG_LVL_ERROR, "MMAP:loadGameObject: Bad header in mmap %s", fileName);
        fclose(file);
        return false;
    }

    if (fileHeader.mmapVersion != MMAP_VERSION)
    {
        sLog.Out(LOG_BASIC, LOG_LVL_ERROR, "MMAP:loadGameObject: %s was built with generator v%i, expected v%i",
                      fileName, fileHeader.mmapVersion, MMAP_VERSION);
        fclose(file);
        return false;
    }
    unsigned char* data = (unsigned char*)dtAlloc(fileHeader.size, DT_ALLOC_PERM);
    MANGOS_ASSERT(data);

    size_t result = fread(data, fileHeader.size, 1, file);
    if (!result)
    {
        sLog.Out(LOG_BASIC, LOG_LVL_ERROR, "MMAP:loadGameObject: Bad header or data in mmap %s", fileName);
        dtFree(data);
        fclose(file);
        return false;
    }

    fclose(file);

    dtNavMesh* mesh = dtAllocNavMesh();
    MANGOS_ASSERT(mesh);
    dtStatus r = mesh->init(data, fileHeader.size, DT_TILE_FREE_DATA);
    if (dtStatusFailed(r))
    {
        dtFreeNavMesh(mesh);
        sLog.Out(LOG_BASIC, LOG_LVL_ERROR, "MMAP:loadGameObject: Failed to initialize dtNavMesh from file %s. Result 0x%x.", fileName, r);
        delete [] fileName;
        return false;
    }
    sLog.Out(LOG_BASIC, LOG_LVL_DETAIL, "MMAP:loadGameObject: Loaded file %s [size=%u]", fileName, fileHeader.size);
    delete [] fileName;

    std::shared_ptr<MMapData> mmap_data = std::make_shared<MMapData>(mesh);
    {
        std::lock_guard<std::mutex> g(lockForModels);
        loadedModels.emplace(displayId, mmap_data);
    }
    return true;
}

dtNavMeshQuery const* MMapManager::GetModelNavMeshQuery(uint32 displayId)
{
    std::shared_ptr<MMapData> mmap;
    {
        std::lock_guard<std::mutex> g(lockForModels);
        MMapDataSet::const_iterator modelIt = loadedModels.find(displayId);
        if (modelIt == loadedModels.end())
            return nullptr;
        mmap = modelIt->second;
    }

    return mmap->GetQuery(displayId, true);
}
}
