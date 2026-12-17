/*
 * This file is part of the CMaNGOS Project. See AUTHORS file for Copyright information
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

#define _CRT_SECURE_NO_DEPRECATE
#include <memory>
#include <cstdio>
#include <iostream>
#include <vector>
#include <list>
#include <errno.h>

#ifdef _WIN32
#include <Windows.h>
#include <sys/stat.h>
#include <direct.h>
#define mkdir _mkdir
#else
#include <sys/stat.h>
#endif

#undef min
#undef max

//#pragma warning(disable : 4505)
//#pragma comment(lib, "Winmm.lib")

#include <map>
#include <unordered_map>

//From Extractor
#include "wdtfile.h"
#include "dbcfile.h"
#include "libmpq/mpq_libmpq.h"

#include "vmapexport.h"
#include "vec3d.h"

//------------------------------------------------------------------------------
// Defines

#define MPQ_BLOCK_SIZE 0x1000

//-----------------------------------------------------------------------------

template<typename T>
static void IgnoreResult(T const&)
{
}

extern ArchiveSet gOpenArchives;

typedef struct
{
    char name[64];
    unsigned int id;
} map_id;

map_id* map_ids;
uint32 map_count;
char output_path[128] = ".";
char input_path[1024] = ".";
bool hasInputPathParam = false;
bool preciseVectorData = true;
// Skip all interactive prompts (for scripted runs)
bool CONF_silent = false;
std::unordered_map<std::string, WMODoodadData> WmoDoodads;

// Constants

//static const char * szWorkDirMaps = ".\\Maps";
const char* szWorkDirWmo = "./Buildings";
const char* RAW_VMAP_MAGIC = "VMAPs05";

// The client's unique id alone does not tell placements apart: edited map files
// (TortoiseWoW's) give the same id to different placements, a WMO here and a
// doodad elsewhere. The assembler keeps one model per id, so every further
// placement with that id would lose its collision. A placement is therefore
// the client id plus the model and where it stands. The same placement listed
// by several map tiles keeps one id; its position can differ in the last
// digits there (Orgrimmar.wmo by 0.2 yd), so half a yard still counts as the
// same place.
struct ObjectPlacement
{
    std::string model;
    Vec3D position;
    uint32 number;
};
std::map<uint32, std::vector<ObjectPlacement> > objectPlacements;
uint32 objectPlacementCount = 0;
std::map<std::pair<uint32, uint16>, uint32> uniqueObjectIds;

uint32 GenerateUniqueObjectId(uint32 clientId, uint16 clientDoodadId, char const* model, Vec3D const& position)
{
    std::vector<ObjectPlacement>& placements = objectPlacements[clientId];
    uint32 number = 0;
    for (ObjectPlacement const& placement : placements)
    {
        Vec3D const distance = placement.position - position;
        if (placement.model == model && distance.lengthSquared() < 0.5f * 0.5f)
        {
            number = placement.number;
            break;
        }
    }
    if (!number)
    {
        number = ++objectPlacementCount;
        placements.push_back(ObjectPlacement{ model, position, number });
    }
    return uniqueObjectIds.emplace(std::make_pair(number, clientDoodadId), uniqueObjectIds.size() + 1).first->second;
}

// Local testing functions

bool FileExists(const char* file)
{
    if (FILE* n = fopen(file, "rb"))
    {
        fclose(n);
        return true;
    }
    return false;
}

void strToLower(char* str)
{
    while (*str)
    {
        *str = tolower(*str);
        ++str;
    }
}

bool ExtractWmo()
{
    bool success = true;

    //const char* ParsArchiveNames[] = {"patch-2.MPQ", "patch.MPQ", "common.MPQ", "expansion.MPQ"};

    for (ArchiveSet::const_iterator ar_itr = gOpenArchives.begin(); ar_itr != gOpenArchives.end() && success; ++ar_itr)
    {
        vector<string> filelist;

        success = (*ar_itr)->GetFileListTo(filelist);
        for (vector<string>::iterator fname = filelist.begin(); fname != filelist.end() && success; ++fname)
        {
            if (fname->find(".wmo") != string::npos)
                success = ExtractSingleWmo(*fname);
        }
    }

    if (success)
        printf("\nExtract wmo complete (No (fatal) errors)\n");

    return success;
}

// File names (lowercase, "farm.wmo") that more than one model path uses.
static StringSet gCollidingModelNames;

// One spelling per model path: lowercase, backslashes, spaces as '_'
// (FixNameSpaces), and .mdx or .mdl read as .m2 (ExtractSingleModel).
static std::string NormalizeModelPath(std::string const& path)
{
    std::string key = path;
    for (char& c : key)
    {
        if (c == '/')
            c = '\\';
        else if (c == ' ')
            c = '_';
        else
            c = char(tolower((unsigned char)c));
    }
    size_t const n = key.size();
    if (n > 4 && (key.compare(n - 4, 4, ".mdx") == 0 || key.compare(n - 4, 4, ".mdl") == 0))
        key.replace(n - 4, 4, ".m2");
    return key;
}

static std::string PlainNameOf(std::string const& key)
{
    size_t const slash = key.rfind('\\');
    return slash == std::string::npos ? key : key.substr(slash + 1);
}

// A WMO group file ends in _NNN.wmo; only root files are models of their own.
static bool IsWmoGroupFile(std::string const& key)
{
    size_t const n = key.size();
    return n > 8 && key.compare(n - 4, 4, ".wmo") == 0 && key[n - 8] == '_' &&
           isdigit((unsigned char)key[n - 7]) && isdigit((unsigned char)key[n - 6]) &&
           isdigit((unsigned char)key[n - 5]);
}

void FindModelNameCollisions()
{
    std::map<std::string, StringSet> pathsByName;
    for (ArchiveSet::const_iterator ar_itr = gOpenArchives.begin(); ar_itr != gOpenArchives.end(); ++ar_itr)
    {
        vector<string> filelist;
        (*ar_itr)->GetFileListTo(filelist);
        for (vector<string>::const_iterator fname = filelist.begin(); fname != filelist.end(); ++fname)
        {
            std::string const key = NormalizeModelPath(*fname);
            size_t const n = key.size();
            bool const isModel = (n > 3 && key.compare(n - 3, 3, ".m2") == 0) ||
                                 (n > 4 && key.compare(n - 4, 4, ".wmo") == 0);
            if (isModel && !IsWmoGroupFile(key))
                pathsByName[PlainNameOf(key)].insert(key);
        }
    }

    for (std::map<std::string, StringSet>::const_iterator itr = pathsByName.begin(); itr != pathsByName.end(); ++itr)
    {
        if (itr->second.size() < 2)
            continue;
        gCollidingModelNames.insert(itr->first);
        printf("Model name used by %u paths, each gets its own file: %s\n", uint32(itr->second.size()), itr->first.c_str());
    }
    printf("%u model file names are shared by different models.\n", uint32(gCollidingModelNames.size()));
}

std::string AddCollisionSuffix(std::string name, std::string const& fullPath)
{
    std::string const key = NormalizeModelPath(fullPath);
    if (gCollidingModelNames.find(PlainNameOf(key)) == gCollidingModelNames.end())
        return name;

    uint32 hash = 2166136261u;                              // 32-bit FNV-1a of the path
    for (char c : key)
    {
        hash ^= (unsigned char)c;
        hash *= 16777619u;
    }

    // "_h" before the digits: ExtractSingleWmo takes a name that ends in '_'
    // and three digits for a WMO group file.
    char suffix[16];
    snprintf(suffix, sizeof(suffix), "_h%08x", hash);
    size_t const dot = name.rfind('.');
    name.insert(dot == std::string::npos ? name.size() : dot, suffix);
    return name;
}

// The client fills an indoor group (MOGP flag 0x2000) that has a liquid type
// but no liquid surface of its own (MLIQ) with liquid. The 1.18.1 client uses
// such groups as submerged passages between groups that hold water (the trench
// at Fray Island, the Karazhan Crypt's shaft, the Isle of Dread cave). The
// server and the navmesh read liquid only from MLIQ, so each such group gets
// the surface of its neighbouring water: the lowest MLIQ surface of a group
// whose box touches its box and that lies above its bottom.
static void FloodSubmergedGroups(std::vector<std::unique_ptr<WMOGroup>> const& groups, std::string const& fname)
{
    float const tolerance = 0.5f;
    std::vector<std::pair<WMOGroup*, float>> flooded;
    for (std::unique_ptr<WMOGroup> const& group : groups)
    {
        if (!(group->mogpFlags & 0x2000) || group->liquidType == 15 || group->hlq)
            continue;

        bool found = false;
        float level = 0.0f;
        for (std::unique_ptr<WMOGroup> const& other : groups)
        {
            float top;
            if (other == group || !other->LiquidTop(top) || top <= group->bbcorn1[2])
                continue;

            bool touch = true;
            for (int i = 0; i < 3; ++i)
                if (group->bbcorn1[i] > other->bbcorn2[i] + tolerance || other->bbcorn1[i] > group->bbcorn2[i] + tolerance)
                    touch = false;
            if (touch && (!found || top < level))
            {
                level = top;
                found = true;
            }
        }
        if (found)
            flooded.emplace_back(group.get(), level);
    }

    // Flooded only now, so that no group takes its water from another
    // flooded group.
    for (auto const& f : flooded)
    {
        printf("Flooding a submerged group of %s at %.2f\n", fname.c_str(), f.second);
        f.first->Flood(f.second);
    }
}

bool ExtractSingleWmo(std::string& fname)
{
    // Copy files from archive
    // Note: This function does not have fallback logic for path variants (underscores vs spaces)

    char szLocalFile[1024];
    char* plain_name = GetPlainName(&fname[0]);
    FixNameCase(plain_name, strlen(plain_name));
    FixNameSpaces(plain_name, strlen(plain_name));
    std::string const localName = AddCollisionSuffix(plain_name, fname);
    snprintf(szLocalFile, sizeof(szLocalFile), "%s/%s", szWorkDirWmo, localName.c_str());

    if (FileExists(szLocalFile))
        return true;

    int p = 0;
    //Select root wmo files
    const char* rchr = strrchr(plain_name, '_');
    if (rchr != NULL)
    {
        char cpy[5] {};
        strncpy(cpy, rchr, sizeof(cpy) - 1);
        for (int i = 0; i < 4; ++i)
        {
            int m = cpy[i];
            if (isdigit(m))
                p++;
        }
    }

    if (p == 3)
        return true;

    bool file_ok = true;
    std::cout << "Extracting " << fname << std::endl;
    WMORoot froot(fname);
    if (!froot.open())
    {
        printf("Couldn't open RootWmo!!!\n");
        return true;
    }
    FILE* output = fopen(szLocalFile, "wb");
    if (!output)
    {
        printf("couldn't open %s for writing!\n", szLocalFile);
        return false;
    }
    froot.ConvertToVMAPRootWmo(output);
    WMODoodadData& doodads = WmoDoodads[localName];
    std::swap(doodads, froot.DoodadData);
    int Wmo_nVertices = 0;
    uint32 RealNbOfGroups = froot.nGroups;
    //printf("root has %d groups\n", froot->nGroups);
    // All groups are read first: a group can take its liquid from the others.
    std::vector<std::unique_ptr<WMOGroup>> groups;
    for (uint32 i = 0; i < froot.nGroups; ++i)
    {
        char temp[1024];
        snprintf(temp, sizeof(temp), "%s", fname.c_str());
        temp[fname.length() - 4] = 0;
        char groupFileName[1024];
        snprintf(groupFileName, sizeof(groupFileName), "%s_%03d.wmo", temp, i);
        //printf("Trying to open groupfile %s\n",groupFileName);

        string s = groupFileName;
        std::unique_ptr<WMOGroup> fgroup(new WMOGroup(s));
        if (!fgroup->open())
        {
            printf("Could not open all Group file for: %s\n", plain_name);
            file_ok = false;
            break;
        }
        groups.push_back(std::move(fgroup));
    }

    if (file_ok)
        FloodSubmergedGroups(groups, fname);

    for (std::unique_ptr<WMOGroup> const& fgroup : groups)
    {
        if (fgroup->ShouldSkip(froot))
        {
            printf("Skipped WMOGroup %s %d", fname.c_str(), fgroup->mogpFlags);
            RealNbOfGroups--;
            continue;
        }

        Wmo_nVertices += fgroup->ConvertToVMAPGroupWmo(output, &froot, preciseVectorData);
        for (uint16 groupReference : fgroup->DoodadReferences)
        {
            if (groupReference >= doodads.Spawns.size())
                continue;

            uint32 doodadNameIndex = doodads.Spawns[groupReference].NameIndex;
            if (froot.ValidDoodadNames.find(doodadNameIndex) == froot.ValidDoodadNames.end())
                continue;

            doodads.References.insert(groupReference);
        }
    }

    fseek(output, 8, SEEK_SET); // store the correct no of vertices
    fwrite(&Wmo_nVertices, sizeof(int), 1, output);
    fseek(output, 12, SEEK_SET); // store the correct no of groups
    fwrite(&RealNbOfGroups, sizeof(uint32), 1, output);
    fclose(output);

    // Delete the extracted file in the case of an error
    if (!file_ok)
        remove(szLocalFile);
    return true;
}

bool ParsMapFiles()
{
    char fn[512];
    char id[10];
    StringSet failedPaths;
    for (unsigned int i = 0; i < map_count; ++i)
    {
        snprintf(id, sizeof(id), "%03u", map_ids[i].id);
        snprintf(fn, sizeof(fn), "World\\Maps\\%s\\%s.wdt", map_ids[i].name, map_ids[i].name);
        WDTFile WDT(fn, map_ids[i].name);
        if (WDT.init(id, map_ids[i].id))
        {
            printf("Processing Map %u\n[", map_ids[i].id);
            for (int x = 0; x < 64; ++x)
            {
                for (int y = 0; y < 64; ++y)
                {
                    if (ADTFile* ADT = WDT.GetMap(x, y))
                    {
                        ADT->init(map_ids[i].id, x, y, failedPaths);
                        delete ADT;
                    }
                }
                printf("#");
                fflush(stdout);
            }
            printf("]\n");
        }
    }

    if (!failedPaths.empty())
    {
        printf("Warning: Some models could not be extracted, see below\n");
        for (StringSet::const_iterator itr = failedPaths.begin(); itr != failedPaths.end(); ++itr)
            printf("Could not find file of model %s\n", itr->c_str());
        return false;
    }
    return true;
}

void getGamePath()
{
#ifdef _WIN32
    snprintf(input_path, sizeof(input_path), "Data\\");
#else
    snprintf(input_path, sizeof(input_path), "Data/");
#endif
}

static bool FileReadable(char const* path)
{
    if (FILE* h = fopen(path, "rb"))
    {
        fclose(h);
        return true;
    }
    return false;
}

// The 1.18.1 client ships patch-3 to patch-9 as "patch-N.mpq". File names are case
// sensitive outside Windows, so try every case of the extension.
static bool ResolveMPQFilename(char* path)
{
    if (FileReadable(path))
        return true;

    size_t len = strlen(path);
    if (len < 4 || path[len - 4] != '.')
        return false;

    char const original[3] = { path[len - 3], path[len - 2], path[len - 1] };
    for (int mask = 0; mask < 8; ++mask)
    {
        path[len - 3] = (mask & 1) ? 'M' : 'm';
        path[len - 2] = (mask & 2) ? 'P' : 'p';
        path[len - 1] = (mask & 4) ? 'Q' : 'q';
        if (FileReadable(path))
            return true;
    }

    path[len - 3] = original[0];
    path[len - 2] = original[1];
    path[len - 1] = original[2];
    return false;
}

bool scan_patches(char* scanmatch, std::vector<std::string>& pArchiveNames)
{
    int i;
    char path[512];

    for (i = 1; i <= 99; i++)
    {
        if (i != 1)
        {
            snprintf(path, sizeof(path), "%s-%d.MPQ", scanmatch, i);
        }
        else
        {
            snprintf(path, sizeof(path), "%s.MPQ", scanmatch);
        }
        if (ResolveMPQFilename(path))
            pArchiveNames.push_back(path);
    }

    return (true);
}

bool fillArchiveNameVector(std::vector<std::string>& pArchiveNames)
{
    if (!hasInputPathParam)
        getGamePath();

    printf("\nGame path: %s\n", input_path);

    char path[512];

    // open expansion and common files
    printf("Opening data files from data directory.\n");
    snprintf(path, sizeof(path), "%sterrain.MPQ", input_path);
    pArchiveNames.push_back(path);
    snprintf(path, sizeof(path), "%smodel.MPQ", input_path);
    pArchiveNames.push_back(path);
    snprintf(path, sizeof(path), "%stexture.MPQ", input_path);
    pArchiveNames.push_back(path);
    snprintf(path, sizeof(path), "%swmo.MPQ", input_path);
    pArchiveNames.push_back(path);
    snprintf(path, sizeof(path), "%sbase.MPQ", input_path);
    pArchiveNames.push_back(path);
    snprintf(path, sizeof(path), "%smisc.MPQ", input_path);
    pArchiveNames.push_back(path);

    // now, scan for the patch levels in the core dir
    printf("Scanning patch levels from data directory.\n");
    snprintf(path, sizeof(path), "%spatch", input_path);
    if (!scan_patches(path, pArchiveNames))
        return (false);

    printf("\n");

    return true;
}

bool processArgv(int argc, char** argv)
{
    bool result = true;
    hasInputPathParam = false;
    preciseVectorData = true;

    for (int i = 1; i < argc; ++i)
    {
        if (strcmp("-s", argv[i]) == 0)
        {
            preciseVectorData = false;
        }
        else if (strcmp("-d", argv[i]) == 0)
        {
            if ((i + 1) < argc)
            {
                hasInputPathParam = true;
                snprintf(input_path, sizeof(input_path), "%s", argv[i + 1]);
                if (input_path[strlen(input_path) - 1] != '\\' && input_path[strlen(input_path) - 1] != '/')
                {
                    size_t inputPathLen = strlen(input_path);
                    snprintf(input_path + inputPathLen, sizeof(input_path) - inputPathLen, "/");
                }
                ++i;
            }
            else
            {
                result = false;
            }
        }
        else if (strcmp("-?", argv[i]) == 0)
        {
            result = false;
        }
        else if (strcmp("-l", argv[i]) == 0)
        {
            preciseVectorData = true;
        }
        else if (strcmp("--silent", argv[i]) == 0)
        {
            CONF_silent = true;
        }
        else
        {
            result = false;
            break;
        }
    }
    if (!result)
    {
        printf("Extract for %s.\n", RAW_VMAP_MAGIC);
        printf("%s [-?][-s][-l][-d <path>][--silent]\n", argv[0]);
        printf("   -s : small size (data size optimization), ~500MB less vmap data.\n");
        printf("   -l : (default) large size, ~500MB more vmap data. (might contain more details)\n");
        printf("   -d <path>: Path to the vector data source folder.\n");
        printf("   --silent : skip all interactive prompts (for scripted runs).\n");
        printf("   -? : This message.\n");
    }
    return result;
}


//xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
// Main
//
// The program must be run with two command line arguments
//
// Arg1 - The source MPQ name (for testing reading and file find)
// Arg2 - Listfile name
//

int main(int argc, char** argv)
{
    bool success = true;

    // Use command line arguments, when some
    if (!processArgv(argc, argv))
        return 1;

    // some simple check if working dir is dirty
    else
    {
        std::string sdir = std::string(szWorkDirWmo) + "/dir";
        std::string sdir_bin = std::string(szWorkDirWmo) + "/dir_bin";
        struct stat status;
        if (!stat(sdir.c_str(), &status) || !stat(sdir_bin.c_str(), &status))
        {
            printf("Your output directory seems to be polluted, please use an empty directory!\n");
            if (!CONF_silent)
            {
                printf("<press return to exit>");
                char garbage[2];
                IgnoreResult(scanf("%c", garbage));
            }
            return 1;
        }
    }

    // Prompt user for vmap resolution (empty input or --silent keeps the -s/-l command line setting)
    bool highRes = preciseVectorData;

    if (!CONF_silent)
    {
        std::string userInput;
        std::cout << "Extract vmaps with high resolution (default = " << (highRes ? "y" : "n") << ")? [y/n]" << std::endl;
        std::getline(std::cin, userInput);
        if (!userInput.empty())
            highRes = userInput.compare("y") == 0;
    }

    std::cout << "High resolution = " << highRes << std::endl;

    if (!CONF_silent)
    {
        std::cout << "Press enter to start extracting vmaps." << std::endl;
        std::cout << "=====================================" << std::endl;
        std::cin.get();
    }

    // Overwrite due to user input
    preciseVectorData = highRes;

    printf("Extract for %s. Beginning work ....\n", RAW_VMAP_MAGIC);
    //xxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
    // Create the working directory
    if (mkdir(szWorkDirWmo
#ifndef _WIN32
              , 0711
#endif
             ))
        success = (errno == EEXIST);

    // prepare archive name list
    std::vector<std::string> archiveNames;
    fillArchiveNameVector(archiveNames);
    for (size_t i = 0; i < archiveNames.size(); ++i)
    {
        MPQArchive* archive = new MPQArchive(archiveNames[i].c_str());
        if (gOpenArchives.empty() || gOpenArchives.front() != archive)
        {
            printf("FATAL ERROR: Could not open MPQ archive '%s'.\n", archiveNames[i].c_str());
            delete archive;
            success = false;
        }
    }

    if (gOpenArchives.empty())
    {
        printf("FATAL ERROR: None MPQ archive found by path '%s'. Use -d option with proper path.\n", input_path);
        return 1;
    }

    // extract data
    if (success)
    {
        FindModelNameCollisions();
        success = ExtractWmo();
    }

    //xxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
    //map.dbc
    if (success)
    {
        DBCFile* dbc = new DBCFile("DBFilesClient\\Map.dbc");
        if (!dbc->open())
        {
            delete dbc;
            printf("FATAL ERROR: Map.dbc not found in data file.\n");
            return 1;
        }
        map_count = dbc->getRecordCount();
        map_ids = new map_id[map_count];
        for (unsigned int x = 0; x < map_count; ++x)
        {
            map_ids[x].id = dbc->getRecord(x).getUInt(0);
            snprintf(map_ids[x].name, sizeof(map_ids[x].name), "%s", dbc->getRecord(x).getString(1));
            printf("Map - %s\n", map_ids[x].name);
        }


        delete dbc;
        bool mapSuccess = ParsMapFiles();
        delete[] map_ids;
        // Extract models, listed in GameObjectDisplayInfo.dbc
        bool goSuccess = ExtractGameobjectModels();

        bool hasWarnings = !mapSuccess || !goSuccess;

        printf("\n");
        if (hasWarnings)
            printf("Extract for %s. Work complete with warnings.\n", RAW_VMAP_MAGIC);
        else
            printf("Extract for %s. Work complete. No errors.\n", RAW_VMAP_MAGIC);
    }
    else
    {
        printf("\n");
        printf("ERROR: Extract for %s. Work NOT complete.\n", RAW_VMAP_MAGIC);
    }

    if (!CONF_silent)
    {
        std::cout << "Press enter to close." << std::endl;
        std::cin.get();
    }

    return success ? 0 : 1;
}
