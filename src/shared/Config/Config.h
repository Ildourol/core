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

#ifndef CONFIG_H
#define CONFIG_H

#include "Common.h"
#include "Platform/Define.h"
#include "Policies/SingletonImp.h"
#include "Policies/ThreadingModel.h"
#include "nonstd/shared_mutex.hpp"
#include <unordered_map>
#include <vector>

class Config
{
 public:
    using Lock = MaNGOS::ClassLevelLockable<Config, nonstd::shared_mutex>;

    bool LoadFromFile(std::string const& filename);
    bool Reload();

    // Adds the configs of the modules built in (etc/modules/<name>.conf next to
    // the main file) to the settings; Reload() reads them again after this.
    bool LoadModulesConfigs();

    bool IsSet(char const* name) const;

    std::string GetStringDefault(char const* name, char const* def) const;
    bool GetBoolDefault(char const* name, bool def) const;
    int32 GetIntDefault(char const* name, int32 def) const;
    float GetFloatDefault(char const* name, float def) const;

    std::string GetFilename() const;
    bool GetValueHelper(char const* name, std::string& result) const;

    // TortoiseWoW module API. VMaNGOS config files have no sections: there
    // is one unnamed root section, and GetKeys lists every key whatever the
    // section asked for.
    bool SetSource(char const* file) { return LoadFromFile(file); }
    void GetRootSections(std::vector<std::string>& sections) const { sections.assign(1, std::string()); }
    void GetKeys(char const* section, std::vector<std::string>& keys) const;

 private:
    friend class MaNGOS::Singleton<Config, Lock>;

    bool ProcessLine(char const* line);
    bool ReadFile(std::string const& filename, bool reportMalformedLines = false);
    bool ReadModulesConfigs();
    std::vector<std::string> GetModuleConfigFiles() const;
    std::string GetConfigDirectory() const;

    std::string m_fileName;
    bool m_withModuleConfigs = false;
    std::unordered_map<std::string, std::string> m_configMap;

    using LockType = nonstd::shared_mutex;
    mutable LockType m_configLock;
};

#define sConfig (MaNGOS::Singleton<Config, Config::Lock>::Instance())

#endif
