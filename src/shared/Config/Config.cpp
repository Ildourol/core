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

#include "Config.h"
#include "Log.h"
#include "Policies/SingletonImp.h"

// Module config files (comma separated), set by CMake from the enabled modules.
#ifndef TW_MODULE_CONFIG_LIST
#define TW_MODULE_CONFIG_LIST ""
#endif

INSTANTIATE_SINGLETON_2(Config, Config::Lock);
INSTANTIATE_CLASS_MUTEX(Config, nonstd::shared_mutex);

static bool IsLineEndChar(char chr)
{
    switch (chr)
    {
        case '\0':
        case '\n':
        case '\r':
            return true;
    }

    return false;
}

bool Config::LoadFromFile(std::string const& filename)
{
    m_fileName = filename;
    return Reload();
}

bool Config::Reload()
{
    std::lock_guard<nonstd::shared_mutex> guard(m_configLock);

    // The settings in use stay when a file cannot be read.
    std::unordered_map<std::string, std::string> previous;
    previous.swap(m_configMap);

    if (ReadFile(m_fileName) && (!m_withModuleConfigs || ReadModulesConfigs()) && !m_configMap.empty())
        return true;

    m_configMap.swap(previous);
    return false;
}

bool Config::ReadFile(std::string const& filename, bool reportMalformedLines)
{
    FILE* pFile = fopen(filename.c_str(), "r");
    if (!pFile)
        return false;

    char buffer[1024];
    uint32 lineNumber = 0;
    while (fgets(buffer, sizeof(buffer), pFile))
    {
        ++lineNumber;
        if (ProcessLine(buffer) || !reportMalformedLines)
            continue;

        // Comments, section headers, and blank or empty settings are accepted.
        std::string const line(buffer);
        auto const first = line.find_first_not_of(" \t\r\n");
        if (first == std::string::npos || line[first] == '#' || line[first] == ';' || line[first] == '[')
            continue;

        auto const endOfName = line.find_first_of("=#", first);
        if (endOfName == std::string::npos || endOfName == first || line[endOfName] != '=')
            sLog.Out(LOG_BASIC, LOG_LVL_ERROR, "Malformed module setting in %s at line %u.", filename.c_str(), lineNumber);
    }

    fclose(pFile);
    return true;
}

std::vector<std::string> Config::GetModuleConfigFiles() const
{
    std::vector<std::string> files;
    std::string const configuredFiles = TW_MODULE_CONFIG_LIST;
    std::string::size_type start = 0;

    while (start < configuredFiles.size())
    {
        std::string::size_type end = configuredFiles.find(',', start);
        if (end == std::string::npos)
            end = configuredFiles.size();

        std::string file = configuredFiles.substr(start, end - start);
        if (!file.empty())
            files.push_back(file);

        start = end + 1;
    }

    return files;
}

std::string Config::GetConfigDirectory() const
{
    std::string::size_type separator = m_fileName.find_last_of("/\\");
    if (separator == std::string::npos)
        return "";

    return m_fileName.substr(0, separator + 1);
}

bool Config::ReadModulesConfigs()
{
    std::string const moduleConfigDirectory = GetConfigDirectory() + "modules/";

    for (std::string const& moduleConfigFile : GetModuleConfigFiles())
    {
        std::string const moduleConfigPath = moduleConfigDirectory + moduleConfigFile;
        if (!ReadFile(moduleConfigPath, true))
        {
            sLog.Out(LOG_BASIC, LOG_LVL_ERROR, "Could not load module configuration file %s.", moduleConfigPath.c_str());
            // The log is not open yet at this point of the start, so the line above may reach no console, and the
            // server then waits for a key press with nothing on the screen: say it on stderr as well.
            fprintf(stderr, "ERROR: module configuration file '%s' is missing or unreadable (expected at %s). "
                            "Copy its .conf.dist from the module's conf folder to the modules folder next to "
                            "mangosd.conf, without the .dist suffix (for TortoiseBots: tortoise_bots.conf).\n",
                    moduleConfigFile.c_str(), moduleConfigPath.c_str());
            fflush(stderr);
            return false;
        }
    }

    return true;
}

bool Config::LoadModulesConfigs()
{
    std::lock_guard<nonstd::shared_mutex> guard(m_configLock);
    m_withModuleConfigs = true;
    return ReadModulesConfigs();
}

enum LineReadStage
{
    STAGE_FIND_NAME,
    STAGE_READ_NAME,
    STAGE_FIND_VALUE,
    STAGE_READ_VALUE
};

bool Config::ProcessLine(char const* line)
{
    LineReadStage stage = STAGE_FIND_NAME;
    std::string name;
    std::string value;

    int i = 0;
    while (!IsLineEndChar(line[i]))
    {
        bool stop = false;
        bool quoteFound = false;

        switch (stage)
        {
            case STAGE_FIND_NAME:
            case STAGE_READ_NAME:
            {
                switch (line[i])
                {
                    case '#': // comment at unexpected place
                    case '[': // section
                        return false;
                    case ' ': // skip white space
                    case '\t':
                        break;
                    case '=': // name has been read
                        if (stage == STAGE_FIND_NAME)
                            return false;
                        if (name.empty())
                            return false;
                        stage = STAGE_FIND_VALUE;
                        break;
                    default:
                        name += line[i];
                        stage = STAGE_READ_NAME;
                        break;
                }
                break;
            }
            case STAGE_FIND_VALUE:
            case STAGE_READ_VALUE:
            {
                switch (line[i])
                {
                    case '#': // comment can only be at end of line, stop reading
                        if (!quoteFound)
                            stop = true;
                        break;
                    case '"': // handle quoted text
                        if (quoteFound)
                            stop = true;
                        else
                        {
                            quoteFound = true;
                            stage = STAGE_READ_VALUE;
                        }
                        break;
                    case ' ': // ignore white space until text found
                    case '\t':
                        if (stage == STAGE_FIND_VALUE)
                            break;
                    default:
                        value += line[i];
                        stage = STAGE_READ_VALUE;
                        break;
                }
                break;
            }
        }

        if (stop)
            break;

        ++i;
    }

    if (name.empty() || value.empty())
        return false;

    if (!m_configMap.insert({ name, value }).second)
    {
        printf("Config setting '%s' appear twice in config! Ignoring second occurrence.\n", name.c_str());
        return false;
    }

    return true;
}

std::string Config::GetFilename() const
{
    return m_fileName;
}

void Config::GetKeys(char const* /*section*/, std::vector<std::string>& keys) const
{
    std::shared_lock<nonstd::shared_mutex> guard(m_configLock);

    keys.clear();
    keys.reserve(m_configMap.size());
    for (auto const& itr : m_configMap)
        keys.push_back(itr.first);
}

bool Config::GetValueHelper(char const* name, std::string &result) const
{
    std::shared_lock<nonstd::shared_mutex> guard(m_configLock);

    auto itr = m_configMap.find(name);
    if (itr == m_configMap.end())
        return false;

    result = itr->second;
    return true;
}

bool Config::IsSet(char const* name) const
{
    std::string val; // we are not interested in the value
    return GetValueHelper(name, val);
}

std::string Config::GetStringDefault(char const* name, char const* def) const
{
    std::string val;
    return GetValueHelper(name, val) ? val.c_str() : def;
}

bool Config::GetBoolDefault(char const* name, bool def) const
{
    std::string val;
    if (!GetValueHelper(name, val))
        return def;

    return val == "true"
        || val == "TRUE"
        || val == "yes"
        || val == "YES"
        || val == "1";
}

int32 Config::GetIntDefault(char const* name, int32 def) const
{
    std::string val;
    return GetValueHelper(name, val) ? std::stoi(val) : def;
}

float Config::GetFloatDefault(char const* name, float def) const
{
    std::string val;
    return GetValueHelper(name, val) ? std::stof(val) : def;
}
