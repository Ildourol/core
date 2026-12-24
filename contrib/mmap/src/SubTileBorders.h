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

#ifndef _SUB_TILE_BORDERS_H
#define _SUB_TILE_BORDERS_H

namespace MMAP
{
    struct Tile;

    // A map tile is built from subTiles * subTiles sub tiles of subTileSize cells, and
    // rcMergePolyMeshes links two of their polygons only where both have an edge with the very
    // same two vertices. The contours of two neighbours are simplified on their own, so along
    // their common line the vertices often differ, and a narrow passage across it is shut.
    // This gives both sides the same vertices wherever a creature can step across the line.
    // Call it when every sub tile has its polygon mesh and still its compact heightfield, and
    // before the detail meshes are built. Returns the number of vertices added.
    int MatchSubTileBorders(Tile* tiles, int subTiles, int subTileSize);
}

#endif
