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

#ifndef VMAPEXPORT_H
#define VMAPEXPORT_H

#define __STDC_LIMIT_MACROS

#include <cstdint>
#include <string>
#include <set>
#include <unordered_map>
#include "loadlib/loadlib.h"

typedef std::set<std::string> StringSet;

enum ModelFlags
{
    MOD_M2 = 1,
    MOD_WORLDSPAWN = 1 << 1,
    MOD_HAS_BOUND = 1 << 2
};

struct WMODoodadData;

extern const char* szWorkDirWmo;
extern const char* RAW_VMAP_MAGIC;                          // vmap magic string for extracted raw vmap data
extern bool CONF_silent;
extern std::unordered_map<std::string, WMODoodadData> WmoDoodads;

class Vec3D;

/* The id a placement gets in dir_bin.
 * @param clientId = the placement's unique id in the map file
 * @param clientDoodadId = 0 for the placement itself, or the number of a doodad inside a placed WMO
 * @param model = the placed model's name (the WMO's for the doodads inside one)
 * @param position = the placement's position (the WMO's for the doodads inside one)
 */
uint32 GenerateUniqueObjectId(uint32 clientId, uint16 clientDoodadId, char const* model, Vec3D const& position);

bool FileExists(const char* file);
void strToLower(char* str);

bool ExtractSingleWmo(std::string& fname);

/* @param origPath = original path of the model, cleaned with fixnamen and fixname2
 * @param fixedName = will store the translated name (if changed)
 * @param failedPaths = Set to collect errors
 */
bool ExtractSingleModel(std::string& origPath, std::string& fixedName, StringSet& failedPaths);

bool ExtractGameobjectModels();

/* Buildings/ is flat, so two models with the same file name in different
 * folders would share one extracted file: the first one extracted wins, and
 * every placement of the other gets its collision. TortoiseWoW's patches add
 * such models (world\custom\farm\farm.wmo next to the stock
 * world\wmo\azeroth\buildings\human_farm\farm.wmo).
 *
 * FindModelNameCollisions() reads every archive's file list once and remembers
 * the file names that more than one path uses. AddCollisionSuffix() gives those
 * models a name of their own, Farm_h1a2b3c4d.wmo (a hash of the full path).
 * All other models keep their names.
 */
void FindModelNameCollisions();
std::string AddCollisionSuffix(std::string name, std::string const& fullPath);

#endif
