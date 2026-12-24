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

#include "SubTileBorders.h"
#include "MapBuilder.h"
#include "RecastAlloc.h"

#include <algorithm>
#include <map>
#include <vector>

namespace
{
    // rcMergePolyMeshes takes two vertices for one when their heights differ by no more.
    const int SAME_HEIGHT = 2;

    // The side of a sub tile that lies on the line, seen from that sub tile.
    struct Side
    {
        rcPolyMesh* mesh;
        rcCompactHeightfield const* chf;
        int across;         // vertex coordinate that is constant on the line: 0 = x, 2 = z
        int along;          // the other one
        int line;           // its value on the line: 0 or the sub tile size
        int cell;           // column or row of the cells next to the line
    };

    struct BorderEdge
    {
        int poly;
        int index;          // the edge starts at this vertex of the polygon
        int lowVertex;
        int highVertex;
        int low;            // position along the line
        int high;
        std::vector<int> spans; // the ground along the edge, a span per cell from low on, -1 = none
    };

    struct Point
    {
        int pos;
        int height;
    };

    // Points to add to an edge of a polygon.
    typedef std::map<std::pair<int, int>, std::vector<Point>> NewPoints;

    // Part of the line where both edges are next to each other and can be crossed.
    struct Contact
    {
        BorderEdge const* a;
        BorderEdge const* b;
        Point low;
        Point high;
    };

    int CountVertices(unsigned short const* poly, int nvp)
    {
        int count = 0;
        while (count < nvp && poly[count] != RC_MESH_NULL_IDX)
            ++count;
        return count;
    }

    rcCompactCell const& GetCell(Side const& side, int pos, int step)
    {
        int const border = side.chf->borderSize;
        int const x = border + (side.across == 0 ? side.cell + step : pos);
        int const z = border + (side.across == 0 ? pos : side.cell + step);
        return side.chf->cells[x + z * side.chf->width];
    }

    // Finds the ground under an edge, from both of its ends. Several floors can lie above each
    // other here, and polygons put together from several regions don't say which these were.
    void FindGround(Side const& side, BorderEdge& edge)
    {
        rcCompactHeightfield const& chf = *side.chf;
        int const count = edge.high - edge.low;
        edge.spans.assign(count, -1);
        for (bool const up : { true, false })
        {
            int height = side.mesh->verts[(up ? edge.lowVertex : edge.highVertex) * 3 + 1];
            int reach = 2 * chf.walkableClimb;  // a vertex has the height of the highest cell around it
            for (int i = 0; i < count; ++i)
            {
                int& found = edge.spans[up ? i : count - 1 - i];
                if (found >= 0)
                    break;

                rcCompactCell const& cell = GetCell(side, up ? edge.low + i : edge.high - 1 - i, 0);
                int best = reach + 1;
                for (unsigned int j = cell.index; j < cell.index + cell.count; ++j)
                {
                    int const difference = rcAbs(int(chf.spans[j].y) - height);
                    if (chf.spans[j].reg && difference < best)
                    {
                        best = difference;
                        found = int(j);
                    }
                }
                if (found < 0)
                    continue;
                height = chf.spans[found].y;
                reach = chf.walkableClimb;
            }
        }
    }

    std::vector<BorderEdge> CollectEdges(Side const& side)
    {
        std::vector<BorderEdge> edges;
        rcPolyMesh const& mesh = *side.mesh;
        for (int i = 0; i < mesh.npolys; ++i)
        {
            unsigned short const* poly = &mesh.polys[i * 2 * mesh.nvp];
            int const count = CountVertices(poly, mesh.nvp);
            // Slivers without area have all vertices on the line; what they link stays as it is.
            int offLine = 0;
            for (int j = 0; j < count; ++j)
                offLine += mesh.verts[poly[j] * 3 + side.across] != side.line;
            if (!offLine)
                continue;

            for (int j = 0; j < count; ++j)
            {
                BorderEdge edge = { i, j, poly[j], poly[(j + 1) % count], 0, 0, {} };
                if (mesh.verts[edge.lowVertex * 3 + side.across] != side.line ||
                    mesh.verts[edge.highVertex * 3 + side.across] != side.line)
                    continue;

                edge.low = mesh.verts[edge.lowVertex * 3 + side.along];
                edge.high = mesh.verts[edge.highVertex * 3 + side.along];
                if (edge.low > edge.high)
                {
                    std::swap(edge.low, edge.high);
                    std::swap(edge.lowVertex, edge.highVertex);
                }
                if (edge.low == edge.high)
                    continue;

                FindGround(side, edge);
                edges.push_back(edge);
            }
        }
        return edges;
    }

    // Both sub tiles rasterized the same ground around the line, so the heightfield of the lower
    // one (a) tells whether its ground continues in the upper one (b), and at which height.
    bool CanCross(Side const& a, BorderEdge const& ea, Side const& b, BorderEdge const& eb, int pos, int& height)
    {
        int const spanA = ea.spans[pos - ea.low];
        int const spanB = eb.spans[pos - eb.low];
        if (spanA < 0 || spanB < 0)
            return false;

        int const connection = rcGetCon(a.chf->spans[spanA], a.across == 0 ? 2 : 1); // Recast's directions x+ and z+
        if (connection == RC_NOT_CONNECTED)
            return false;

        int const heightB = b.chf->spans[spanB].y;
        int const beyond = a.chf->spans[GetCell(a, pos, 1).index + connection].y;
        height = rcMax(int(a.chf->spans[spanA].y), heightB);
        return rcAbs(heightB - beyond) <= 1;
    }

    bool FindContact(Side const& a, BorderEdge const& ea, Side const& b, BorderEdge const& eb, Contact& contact)
    {
        int low = rcMax(ea.low, eb.low);
        int high = rcMin(ea.high, eb.high);
        int first = -1, last = -1, firstHeight = 0, lastHeight = 0, height = 0;
        for (int pos = low; pos < high; ++pos)
        {
            if (!CanCross(a, ea, b, eb, pos, height))
                continue;
            if (first < 0)
            {
                first = pos;
                firstHeight = height;
            }
            last = pos;
            lastHeight = height;
        }
        contact.a = &ea;
        contact.b = &eb;

        // Edges that fit already are linked in any case and have to stay so.
        int const lowHeight = a.mesh->verts[ea.lowVertex * 3 + 1];
        int const highHeight = a.mesh->verts[ea.highVertex * 3 + 1];
        if (ea.low == eb.low && ea.high == eb.high &&
            rcAbs(lowHeight - int(b.mesh->verts[eb.lowVertex * 3 + 1])) <= SAME_HEIGHT &&
            rcAbs(highHeight - int(b.mesh->verts[eb.highVertex * 3 + 1])) <= SAME_HEIGHT)
        {
            contact.low = { low, lowHeight };
            contact.high = { high, highHeight };
            return true;
        }

        if (first < 0)
            return false;

        // Simplified edges are a cell or two off anyway; cut them only where more is blocked.
        int const tolerance = 2;
        contact.low = { first - low > tolerance ? first : low, firstHeight };
        contact.high = { high - last - 1 > tolerance ? last + 1 : high, lastHeight };
        return true;
    }

    bool AddPoint(NewPoints& points, BorderEdge const& edge, Point const& point)
    {
        if (point.pos <= edge.low || point.pos >= edge.high)
            return false;
        std::vector<Point>& list = points[std::make_pair(edge.poly, edge.index)];
        for (Point const& other : list)
            if (other.pos == point.pos)
                return false;
        list.push_back(point);
        return true;
    }

    // Adds the vertices and the new points of one edge of a contact to the other one.
    bool PassOn(Side const& from, BorderEdge const& fromEdge, NewPoints const& fromPoints,
                BorderEdge const& toEdge, NewPoints& toPoints, Contact const& contact)
    {
        std::vector<Point> list;
        for (int vertex : { fromEdge.lowVertex, fromEdge.highVertex })
            list.push_back({ from.mesh->verts[vertex * 3 + from.along], from.mesh->verts[vertex * 3 + 1] });
        auto const itr = fromPoints.find(std::make_pair(fromEdge.poly, fromEdge.index));
        if (itr != fromPoints.end())
            list.insert(list.end(), itr->second.begin(), itr->second.end());

        bool added = false;
        for (Point const& point : list)
            if (point.pos >= contact.low.pos && point.pos <= contact.high.pos)
                added |= AddPoint(toPoints, toEdge, point);
        return added;
    }

    void AddPoints(Side const& a, NewPoints& pointsA, Side const& b, NewPoints& pointsB, std::vector<Contact> const& contacts)
    {
        // An edge can touch several on the other side, and what it gets from one all others need
        // too. The places are those of the vertices there are, so this comes to an end.
        auto const passOn = [&]()
        {
            bool changed = true;
            while (changed)
            {
                changed = false;
                for (Contact const& contact : contacts)
                {
                    changed |= PassOn(a, *contact.a, pointsA, *contact.b, pointsB, contact);
                    changed |= PassOn(b, *contact.b, pointsB, *contact.a, pointsA, contact);
                }
            }
        };

        // Real vertices first: where a cut falls on one, its height counts.
        passOn();
        for (Contact const& contact : contacts)
        {
            for (Point const& point : { contact.low, contact.high })
            {
                AddPoint(pointsA, *contact.a, point);
                AddPoint(pointsB, *contact.b, point);
            }
        }
        passOn();
    }

    int DoubleArea(std::vector<unsigned short> const& verts, std::vector<int> const& loop, size_t from, size_t to)
    {
        int area = 0;
        unsigned short const* o = &verts[loop[from] * 3];
        for (size_t i = from + 1; i < to; ++i)
        {
            unsigned short const* p = &verts[loop[i] * 3];
            unsigned short const* q = &verts[loop[i + 1] * 3];
            area += (p[0] - o[0]) * (q[2] - o[2]) - (q[0] - o[0]) * (p[2] - o[2]);
        }
        return rcAbs(area);
    }

    // Cuts a convex polygon until no part has more than nvp vertices.
    bool SplitPolygon(std::vector<unsigned short> const& verts, std::vector<int> const& loop, int nvp, std::vector<std::vector<int>>& parts)
    {
        if (loop.size() <= size_t(nvp))
        {
            parts.push_back(loop);
            return true;
        }

        int const total = DoubleArea(verts, loop, 0, loop.size() - 1);
        int best = 0;
        size_t bestFrom = 0, bestTo = 0;
        for (size_t from = 0; from + 2 < loop.size(); ++from)
        {
            for (size_t to = from + 2; to < loop.size(); ++to)
            {
                if (from == 0 && to == loop.size() - 1)
                    continue;
                int const area = DoubleArea(verts, loop, from, to);
                int const smaller = rcMin(area, total - area);
                if (smaller > best)
                {
                    best = smaller;
                    bestFrom = from;
                    bestTo = to;
                }
            }
        }
        if (!best)
            return false;

        std::vector<int> const first(loop.begin() + bestFrom, loop.begin() + bestTo + 1);
        std::vector<int> second(loop.begin() + bestTo, loop.end());
        second.insert(second.end(), loop.begin(), loop.begin() + bestFrom + 1);
        return SplitPolygon(verts, first, nvp, parts) && SplitPolygon(verts, second, nvp, parts);
    }

    template <typename T>
    void Replace(T*& target, std::vector<T> const& source)
    {
        rcFree(target);
        target = static_cast<T*>(rcAlloc(sizeof(T) * source.size(), RC_ALLOC_PERM));
        std::copy(source.begin(), source.end(), target);
    }

    // points[i] belongs to side i of the sub tile: x-, x+, z-, z+.
    int RebuildMesh(rcPolyMesh& mesh, NewPoints const (&points)[4], int subTileSize)
    {
        int const nvp = mesh.nvp;
        int added = 0;
        std::vector<unsigned short> verts(mesh.verts, mesh.verts + mesh.nverts * 3);
        std::vector<unsigned short> polys, regs;
        std::vector<unsigned char> areas;

        for (int i = 0; i < mesh.npolys; ++i)
        {
            unsigned short const* poly = &mesh.polys[i * 2 * nvp];
            int const count = CountVertices(poly, nvp);
            size_t const oldVerts = verts.size();
            std::vector<int> loop;
            for (int j = 0; j < count; ++j)
            {
                loop.push_back(poly[j]);
                for (int side = 0; side < 4; ++side)
                {
                    auto const itr = points[side].find(std::make_pair(i, j));
                    if (itr == points[side].end())
                        continue;

                    int const along = side < 2 ? 2 : 0;
                    bool const rising = mesh.verts[poly[j] * 3 + along] < mesh.verts[poly[(j + 1) % count] * 3 + along];
                    std::vector<Point> list = itr->second;
                    std::sort(list.begin(), list.end(), [rising](Point const& a, Point const& b)
                    {
                        return rising ? a.pos < b.pos : a.pos > b.pos;
                    });
                    for (Point const& point : list)
                    {
                        unsigned short vertex[3];
                        vertex[along] = static_cast<unsigned short>(point.pos);
                        vertex[1] = static_cast<unsigned short>(point.height);
                        vertex[2 - along] = static_cast<unsigned short>(side % 2 ? subTileSize : 0);
                        loop.push_back(int(verts.size() / 3));
                        verts.insert(verts.end(), vertex, vertex + 3);
                    }
                }
            }

            std::vector<std::vector<int>> parts;
            if (!SplitPolygon(verts, loop, nvp, parts))
            {
                verts.resize(oldVerts);
                parts.assign(1, std::vector<int>(poly, poly + count));
            }
            added += int((verts.size() - oldVerts) / 3);

            for (std::vector<int> const& part : parts)
            {
                size_t const start = polys.size();
                polys.resize(start + 2 * nvp, RC_MESH_NULL_IDX);
                for (size_t j = 0; j < part.size(); ++j)
                {
                    polys[start + j] = static_cast<unsigned short>(part[j]);
                    // The links between polygons are found again by rcMergePolyMeshes; it only
                    // needs the marks of the edges on the rim, as rcBuildPolyMesh sets them.
                    unsigned short const* va = &verts[part[j] * 3];
                    unsigned short const* vb = &verts[part[(j + 1) % part.size()] * 3];
                    unsigned short& link = polys[start + nvp + j];
                    if (va[0] == 0 && vb[0] == 0)
                        link = 0x8000 | 0;
                    else if (va[2] == subTileSize && vb[2] == subTileSize)
                        link = 0x8000 | 1;
                    else if (va[0] == subTileSize && vb[0] == subTileSize)
                        link = 0x8000 | 2;
                    else if (va[2] == 0 && vb[2] == 0)
                        link = 0x8000 | 3;
                }
                regs.push_back(mesh.regs[i]);
                areas.push_back(mesh.areas[i]);
            }
        }

        mesh.nverts = int(verts.size() / 3);
        mesh.npolys = mesh.maxpolys = int(regs.size());
        Replace(mesh.verts, verts);
        Replace(mesh.polys, polys);
        Replace(mesh.regs, regs);
        Replace(mesh.areas, areas);
        Replace(mesh.flags, std::vector<unsigned short>(regs.size(), 0));
        return added;
    }
}

namespace MMAP
{
    int MatchSubTileBorders(Tile* tiles, int subTiles, int subTileSize)
    {
        struct Line
        {
            Side a, b;
            NewPoints* pointsA;
            NewPoints* pointsB;
            std::vector<BorderEdge> edgesA, edgesB;
            std::vector<Contact> contacts;
        };

        struct SubTilePoints
        {
            NewPoints side[4];
        };

        auto const usable = [](Tile const& tile) { return tile.pmesh && tile.chf && !tile.cset && tile.pmesh->npolys; };
        std::vector<SubTilePoints> points(subTiles * subTiles);
        std::vector<Line> lines;
        for (int z = 0; z < subTiles; ++z)
        {
            for (int x = 0; x < subTiles; ++x)
            {
                int const index = x + z * subTiles;
                Tile& tile = tiles[index];
                if (!usable(tile))
                    continue;

                for (int across : { 0, 2 })
                {
                    if ((across == 0 ? x : z) + 1 == subTiles)
                        continue;
                    int const nextIndex = index + (across == 0 ? 1 : subTiles);
                    Tile& next = tiles[nextIndex];
                    if (!usable(next))
                        continue;

                    Line line;
                    line.a = { tile.pmesh, tile.chf, across, 2 - across, subTileSize, subTileSize - 1 };
                    line.b = { next.pmesh, next.chf, across, 2 - across, 0, 0 };
                    line.pointsA = &points[index].side[across + 1];
                    line.pointsB = &points[nextIndex].side[across];
                    lines.push_back(line);
                }
            }
        }

        for (Line& line : lines)
        {
            line.edgesA = CollectEdges(line.a);
            line.edgesB = CollectEdges(line.b);
            for (BorderEdge const& ea : line.edgesA)
            {
                for (BorderEdge const& eb : line.edgesB)
                {
                    Contact contact;
                    if (ea.low < eb.high && eb.low < ea.high && FindContact(line.a, ea, line.b, eb, contact))
                        line.contacts.push_back(contact);
                }
            }
        }

        for (Line& line : lines)
            AddPoints(line.a, *line.pointsA, line.b, *line.pointsB, line.contacts);

        int added = 0;
        for (int i = 0; i < subTiles * subTiles; ++i)
        {
            NewPoints const (&side)[4] = points[i].side;
            if (!side[0].empty() || !side[1].empty() || !side[2].empty() || !side[3].empty())
                added += RebuildMesh(*tiles[i].pmesh, side, subTileSize);
        }
        return added;
    }
}
