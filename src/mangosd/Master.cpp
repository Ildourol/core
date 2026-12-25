/*
 * Copyright (C) 2005-2011 MaNGOS <http://getmangos.com/>
 * Copyright (C) 2009-2011 MaNGOSZero <https://github.com/mangos/zero>
 * Copyright (C) 2011-2016 Nostalrius <https://nostalrius.org>
 * Copyright (C) 2016-2017 Elysium Project <https://github.com/elysium-project>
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

/** \file
    \ingroup mangosd
*/

#include <algorithm>
#include <cctype>
#include <cstring>
#include <fstream>
#include <map>
#include <memory>
#include <set>
#include <sstream>
#include <string>
#include <utility>
#include <vector>
#ifdef _WIN32
// windows.h is already included after winsock2.h via Common.h
#else
#include <dirent.h>
#include <sys/stat.h>
#endif

#include "Common.h"
#include "Master.h"
#include "WorldSocket.h"
#include "WorldRunnable.h"
#include "World.h"
#include "ScriptObjects.h"
#include "Log.h"
#include "Timer.h"
#include "Policies/SingletonImp.h"
#include "SystemConfig.h"
#include "Config/Config.h"
#include "Database/DatabaseEnv.h"
#include "CliRunnable.h"
#include "remote/RemoteAccess/RASocket.h"
#include "remote/soap/MaNGOSsoap.h"
#include "Util.h"
#include "MassMailMgr.h"
#include "DBCStores.h"
#include "WorldSocketMgr.h"
#include "IO/Context/IoContext.h"
#include "IO/Multithreading/CreateThread.h"
#include "IO/Networking/AsyncSocketAcceptor.h"
#include "IO/Timer/AsyncSystemTimer.h"

#include "generated/revision.h"
#include "migrations_list.h"

#ifndef WIN32
#include "PosixDaemon.h"
#include <unistd.h>
#endif

#include <signal.h>

#ifdef WIN32
#include "ServiceWin32.h"
extern volatile int m_ServiceStatus;
#endif

INSTANTIATE_SINGLETON_1(Master);

volatile uint32 Master::m_masterLoopCounter = 0;
volatile bool Master::m_handleSigvSignals = false;

void freezeDetector(uint32 _delaytime)
{
    if (!_delaytime)
        return;
    sLog.Out(LOG_BASIC, LOG_LVL_MINIMAL, "Starting up anti-freeze thread (%u seconds max stuck time)...", _delaytime / 1000);
    uint32 loops = 0;
    uint32 lastchange = 0;
    while (!World::IsStopped())
    {
        std::this_thread::sleep_for(std::chrono::seconds(1));

        uint32 curtime = WorldTimer::getMSTime();
        //sLog.Out(LOG_BASIC, LOG_LVL_DEBUG, "anti-freeze: time=%u, counters=[%u; %u]",curtime,Master::m_masterLoopCounter,World::m_worldLoopCounter);

        // normal work
        if (loops != World::m_worldLoopCounter)
        {
            lastchange = curtime;
            loops = World::m_worldLoopCounter;
        }
        // possible freeze
#ifdef NDEBUG
        else if (WorldTimer::getMSTimeDiff(lastchange, curtime) > _delaytime)
        {
            sLog.Out(LOG_BASIC, LOG_LVL_ERROR, "World Thread hangs, kicking out server!");
            std::terminate();              // bang crash
        }
#endif
    }
    // Fix crash au shutdown du serv. sLog n'existe plus ici.
    //sLog.Out(LOG_BASIC, LOG_LVL_MINIMAL, "Anti-freeze thread exiting without problems.");
}

std::unique_ptr<IO::Networking::AsyncSocketAcceptor> SetupRemoteAccessServer(IO::IoContext* ioCtx)
{
    std::string raBindIp = sConfig.GetStringDefault("Ra.IP", "0.0.0.0");
    uint16 raBindPort = sConfig.GetIntDefault("Ra.Port", 3443);

    std::unique_ptr<IO::Networking::AsyncSocketAcceptor> raServer = IO::Networking::AsyncSocketAcceptor::CreateAndBindServer(ioCtx, raBindIp, raBindPort);
    if (!raServer)
    {
        sLog.Out(LOG_BASIC, LOG_LVL_ERROR, "MaNGOS RA can not bind to port %d on %s", raBindPort, raBindIp.c_str());
        return nullptr;
    }
    raServer->AutoAcceptSocketsUntilClose([ioCtx](IO::Networking::SocketDescriptor socketDescriptor)
    {
        // Create a socket and attach it to our global ioCtx
        std::make_shared<RASocket>(IO::Networking::AsyncSocket(ioCtx, std::move(socketDescriptor)))->Start();
    });
    sLog.Out(LOG_BASIC, LOG_LVL_BASIC, "Starting Remote access listener on %s:%d", raBindIp.c_str(), raBindPort);

    return raServer;
}

Master::Master()
{
}

Master::~Master()
{
}

// Main function
int Master::Run()
{
    // worldd PID file creation
    std::string pidFilePath = sConfig.GetStringDefault("PidFile", "");
    if (!pidFilePath.empty())
    {
        uint32 pid = CreatePIDFile(pidFilePath);
        if (!pid)
        {
            sLog.Out(LOG_BASIC, LOG_LVL_ERROR, "Cannot create PID file %s.\n", pidFilePath.c_str());
            Log::WaitBeforeContinueIfNeed();
            return 1;
        }

        sLog.Out(LOG_BASIC, LOG_LVL_BASIC, "Daemon PID: %u\n", pid);
    }

    // Start the databases
    if (!_StartDB())
    {
        Log::WaitBeforeContinueIfNeed();
        return 1;
    }

    {
        std::unique_ptr<QueryResult> result{LoginDatabase.PQuery("SELECT `name` FROM `realmlist` WHERE `id` = %d", realmID)};
        if (!result)
        {
            sLog.Out(LOG_BASIC, LOG_LVL_ERROR, "Config contains invalid realmID %d, make sure its set in the `realmlist` table", realmID);
            Log::WaitBeforeContinueIfNeed();
            return 1;
        }
        realmName = (*result)[0].GetCppString();
    }

    sLog.Out(LOG_BASIC, LOG_LVL_MINIMAL, "World server is running realm ID: %d Name: \"%s\"", realmID, realmName.c_str());
    sLog.Out(LOG_BASIC, LOG_LVL_MINIMAL, "");

    std::unique_ptr<IO::IoContext> ioCtxUniquePtr = IO::IoContext::CreateIoContext();
    IO::IoContext* ioCtx = ioCtxUniquePtr.get();
    std::vector<std::thread> ioCtxRunners;
    int ioNetworkThreadCount = sConfig.GetIntDefault("Network.Threads", 1);
    if (ioNetworkThreadCount <= 0)
    {
        sLog.Out(LOG_BASIC, LOG_LVL_ERROR, "Config 'Network.Threads' must be greater than 0");
        World::StopNow(ERROR_EXIT_CODE);
        return 1;
    }
    for (int32 i = 0; i < ioNetworkThreadCount; ++i)
    {
        ioCtxRunners.emplace_back(IO::Multithreading::CreateThread("IO[" + std::to_string(i) + "]", [ioCtx]()
        {
            ioCtx->RunUntilShutdown();
        }));
    }

    // Initialize the World
    sWorld.SetInitialWorldSettings();

#ifndef WIN32
    detachDaemon();
#endif
    // server loaded successfully => enable async DB requests
    // this is done to forbid any async transactions during server startup!
    CharacterDatabase.AllowAsyncTransactions();
    WorldDatabase.AllowAsyncTransactions();
    LoginDatabase.AllowAsyncTransactions();
    LogsDatabase.AllowAsyncTransactions();

    // Catch termination signals
    _HookSignals();

    // Launch WorldRunnable thread
    std::thread world_thread = IO::Multithreading::CreateThread("WorldRunnable", WorldRunnable());
    // world_thread.setPriority(ACE_Based::Highest); // TODO

    // set realmbuilds depend on mangosd expected builds, and set server online
    {
        std::string builds = AcceptableClientBuildsListStr();
        LoginDatabase.escape_string(builds);

        LoginDatabase.PExecute("UPDATE `realmlist` SET `realmflags` = `realmflags` & ~(%u), `population` = 0, `realmbuilds` = '%s'  WHERE `id` = '%u'", REALM_FLAG_OFFLINE, builds.c_str(), realmID);
    }

    std::unique_ptr<std::thread> cliThread = nullptr;

#ifdef WIN32
    if (sConfig.GetBoolDefault("Console.Enable", true) && (m_ServiceStatus == -1)/* need disable console in service mode*/)
#else
    if (sConfig.GetBoolDefault("Console.Enable", true))
#endif
    {
        // Launch CliRunnable thread
        cliThread = IO::Multithreading::CreateThreadPtr("CLI", CliRunnable());
    }

    std::unique_ptr<IO::Networking::AsyncSocketAcceptor> remoteAccessServer = nullptr;
    if (sConfig.GetBoolDefault("Ra.Enable", false))
        remoteAccessServer = SetupRemoteAccessServer(ioCtx);

    // Handle affinity for multiple processors and process priority on Windows
#ifdef WIN32
    {
        HANDLE hProcess = ::GetCurrentProcess();

        uint32 Aff = sConfig.GetIntDefault("UseProcessors", 0);
        if (Aff > 0)
        {
            ULONG_PTR appAff;
            ULONG_PTR sysAff;

            if (::GetProcessAffinityMask(hProcess, &appAff, &sysAff))
            {
                ULONG_PTR curAff = Aff & appAff;            // remove non accessible processors

                if (!curAff)
                {
                    sLog.Out(LOG_BASIC, LOG_LVL_ERROR, "Processors marked in UseProcessors bitmask (hex) %x not accessible for mangosd. Accessible processors bitmask (hex): %x",Aff,appAff);
                }
                else
                {
                    if (::SetProcessAffinityMask(hProcess, curAff))
                        sLog.Out(LOG_BASIC, LOG_LVL_MINIMAL, "Using processors (bitmask, hex): %x", curAff);
                    else
                        sLog.Out(LOG_BASIC, LOG_LVL_ERROR, "Can't set used processors (hex): %x", curAff);
                }
            }
            sLog.Out(LOG_BASIC, LOG_LVL_MINIMAL, "");
        }

        bool Prio = sConfig.GetBoolDefault("ProcessPriority", false);

     // if(Prio && (m_ServiceStatus == -1)/* need set to default process priority class in service mode*/)
        if(Prio)
        {
            if (::SetPriorityClass(hProcess,HIGH_PRIORITY_CLASS))
                sLog.Out(LOG_BASIC, LOG_LVL_MINIMAL, "mangosd process priority class set to HIGH");
            else
                sLog.Out(LOG_BASIC, LOG_LVL_ERROR, "Can't set mangosd process priority class.");
        }
    }
#endif

    (void)sAsyncSystemTimer; // <-- Pre-Initialize SystemTimer
    IO::Multithreading::RenameCurrentThread("mangosd-main");

    // Start soap serving thread
    std::unique_ptr<std::thread> soap_thread = nullptr;

    if (sConfig.GetBoolDefault("SOAP.Enabled", false))
    {
        std::string soapBindIp = sConfig.GetStringDefault("SOAP.IP", "127.0.0.1");
        uint16 soapBindPort = sConfig.GetIntDefault("SOAP.Port", 7878);
        soap_thread = StartSoapThread(soapBindIp, soapBindPort);
    }

    // Start up freeze catcher thread
    std::unique_ptr<std::thread> freeze_thread = nullptr;
    if (uint32 freeze_delay = sConfig.GetIntDefault("MaxCoreStuckTime", 0))
    {
        freeze_thread = IO::Multithreading::CreateThreadPtr("FreezeDetector", std::bind(&freezeDetector, freeze_delay * 1000));
    }

    // Launch the world listener socket
    std::string bindIp = sConfig.GetStringDefault("BindIP", "0.0.0.0");
    uint16 bindPort = sWorld.getConfig(CONFIG_UINT32_PORT_WORLD);
    int socketOutByteBufferSize = sConfig.GetIntDefault("Network.SystemSendBuffer", -1);
    bool doExplicitTcpNoDelay = sConfig.GetBoolDefault("Network.TcpNoDelay", true);
    std::vector<std::string> trustedProxyIps = SplitStringByDelimiter(sConfig.GetStringDefault("Network.TrustedProxyServers", ""), ',');

    WorldSocketMgrOptions socketOptions
    {
        bindIp,
        bindPort,
        socketOutByteBufferSize,
        doExplicitTcpNoDelay,
        trustedProxyIps,
    };

    if (!sWorldSocketMgr.StartWorldNetworking(ioCtx, socketOptions))
    {
        Log::WaitBeforeContinueIfNeed();
        World::StopNow(ERROR_EXIT_CODE);
    }
    else
    {
        ScriptRegistry<ServerScript>::ForEachEnabledHook(SERVERHOOK_ON_NETWORK_START, [](ServerScript* script)
        {
            script->OnNetworkStart();
        });
    }

    world_thread.join(); // <-- This will block until the world stops

    _UnhookSignals(); // Remove signal handling before leaving

    if (freeze_thread)
        freeze_thread->join();

    if (soap_thread)
        soap_thread->join();

    // Set server offline in realmlist
    LoginDatabase.DirectPExecute("UPDATE realmlist SET realmflags = realmflags | %u WHERE id = '%u'", REALM_FLAG_OFFLINE, realmID);

    sWorldSocketMgr.StopWorldNetworking();
    ScriptRegistry<ServerScript>::ForEachEnabledHook(SERVERHOOK_ON_NETWORK_STOP, [](ServerScript* script)
    {
        script->OnNetworkStop();
    });

    if (remoteAccessServer)
    {
        sLog.Out(LOG_BASIC, LOG_LVL_MINIMAL, "Stop remote access...");
        remoteAccessServer->ClosePortAndStopAcceptingNewConnections();
        remoteAccessServer.reset();
    }

    sLog.Out(LOG_BASIC, LOG_LVL_MINIMAL, "Stop system timers...");
    sAsyncSystemTimer.RemoveAllTimersAndStopThread();

    sLog.Out(LOG_BASIC, LOG_LVL_MINIMAL, "Stop IO context...");
    ioCtx->Shutdown();
    for (std::thread& thread : ioCtxRunners)
        thread.join();

    // Clean account database before leaving
    sLog.Out(LOG_BASIC, LOG_LVL_MINIMAL, "Cleaning character database...");
    clearOnlineAccounts();

    // send all still queued mass mails (before DB connections shutdown)
    sLog.Out(LOG_BASIC, LOG_LVL_MINIMAL, "Sending queued mail...");
    sMassMailMgr.Update(true);

    // Wait for DB delay threads to end
    sLog.Out(LOG_BASIC, LOG_LVL_MINIMAL, "Closing database connections...");
    CharacterDatabase.StopServer();
    WorldDatabase.StopServer();
    LoginDatabase.StopServer();
    LogsDatabase.StopServer();

    sLog.Out(LOG_BASIC, LOG_LVL_MINIMAL, "Halting process...");

    if (cliThread)
    {

#ifdef WIN32
        // this only way to terminate CLI thread exist at Win32 (alt. way exist only in Windows Vista API)
        //_exit(1);
        // send keyboard input to safely unblock the CLI thread when stdin is a real console
        HANDLE hStdIn = ::GetStdHandle(STD_INPUT_HANDLE);
        DWORD consoleMode = 0;
        bool wroteConsoleInput = false;
        if (hStdIn != nullptr && hStdIn != INVALID_HANDLE_VALUE &&
            ::GetFileType(hStdIn) == FILE_TYPE_CHAR &&
            ::GetConsoleMode(hStdIn, &consoleMode))
        {
            INPUT_RECORD b[4]{};
            b[0].EventType = KEY_EVENT;
            b[0].Event.KeyEvent.bKeyDown = TRUE;
            b[0].Event.KeyEvent.uChar.AsciiChar = 'X';
            b[0].Event.KeyEvent.wVirtualKeyCode = 'X';
            b[0].Event.KeyEvent.wRepeatCount = 1;

            b[1].EventType = KEY_EVENT;
            b[1].Event.KeyEvent.bKeyDown = FALSE;
            b[1].Event.KeyEvent.uChar.AsciiChar = 'X';
            b[1].Event.KeyEvent.wVirtualKeyCode = 'X';
            b[1].Event.KeyEvent.wRepeatCount = 1;

            b[2].EventType = KEY_EVENT;
            b[2].Event.KeyEvent.bKeyDown = TRUE;
            b[2].Event.KeyEvent.dwControlKeyState = 0;
            b[2].Event.KeyEvent.uChar.AsciiChar = '\r';
            b[2].Event.KeyEvent.wVirtualKeyCode = VK_RETURN;
            b[2].Event.KeyEvent.wRepeatCount = 1;
            b[2].Event.KeyEvent.wVirtualScanCode = 0x1c;

            b[3].EventType = KEY_EVENT;
            b[3].Event.KeyEvent.bKeyDown = FALSE;
            b[3].Event.KeyEvent.dwControlKeyState = 0;
            b[3].Event.KeyEvent.uChar.AsciiChar = '\r';
            b[3].Event.KeyEvent.wVirtualKeyCode = VK_RETURN;
            b[3].Event.KeyEvent.wVirtualScanCode = 0x1c;
            b[3].Event.KeyEvent.wRepeatCount = 1;
            DWORD numb = 0;
            wroteConsoleInput = (::WriteConsoleInput(hStdIn, b, 4, &numb) != FALSE);
        }

        if (!wroteConsoleInput)
        {
            // When stdin is redirected (e.g. a pipe), WriteConsoleInput does not apply.
            // Cancel the CLI thread's synchronous read so fgets returns and the thread exits.
            HANDLE hCli = static_cast<HANDLE>(cliThread->native_handle());
            if (hCli != nullptr && hCli != INVALID_HANDLE_VALUE)
            {
                for (int attempt = 0; attempt < 50; ++attempt)
                {
                    DWORD const waitResult = ::WaitForSingleObject(hCli, 100);
                    if (waitResult == WAIT_OBJECT_0)
                        break;
                    if (waitResult != WAIT_TIMEOUT)
                    {
                        sLog.Out(LOG_BASIC, LOG_LVL_ERROR, "WaitForSingleObject on CLI thread failed (%lu) during shutdown.", static_cast<unsigned long>(::GetLastError()));
                        break;
                    }

                    if (!::CancelSynchronousIo(hCli))
                    {
                        DWORD const err = ::GetLastError();
                        if (err != ERROR_NOT_FOUND)
                        {
                            sLog.Out(LOG_BASIC, LOG_LVL_ERROR, "CancelSynchronousIo on CLI thread failed (%lu) during shutdown.", static_cast<unsigned long>(err));
                            break;
                        }
                    }
                }
            }
        }
#else
        ::fclose(stdin);
#endif
        if (cliThread->joinable())
            cliThread->join();
    }

    // Exit the process with specified return value
    return World::GetExitCode();
}

namespace
{
bool IsDirectory(std::string const& path)
{
#ifdef _WIN32
    DWORD attrs = GetFileAttributesA(path.c_str());
    return attrs != INVALID_FILE_ATTRIBUTES && (attrs & FILE_ATTRIBUTE_DIRECTORY) != 0;
#else
    struct stat st {};
    return stat(path.c_str(), &st) == 0 && S_ISDIR(st.st_mode);
#endif
}

bool FileExists(std::string const& path)
{
#ifdef _WIN32
    DWORD attrs = GetFileAttributesA(path.c_str());
    return attrs != INVALID_FILE_ATTRIBUTES && (attrs & FILE_ATTRIBUTE_DIRECTORY) == 0;
#else
    struct stat st {};
    return stat(path.c_str(), &st) == 0 && S_ISREG(st.st_mode);
#endif
}

std::string TrimAscii(std::string const& s)
{
    size_t start = 0;
    while (start < s.size() && std::isspace(static_cast<unsigned char>(s[start])))
        ++start;
    size_t end = s.size();
    while (end > start && std::isspace(static_cast<unsigned char>(s[end - 1])))
        --end;
    return s.substr(start, end - start);
}

std::string ToLowerAscii(std::string const& s)
{
    std::string out;
    out.reserve(s.size());
    for (size_t i = 0; i < s.size(); ++i)
        out.push_back(static_cast<char>(std::tolower(static_cast<unsigned char>(s[i]))));
    return out;
}

std::string BaseNamePosix(std::string const& path)
{
    size_t pos = path.find_last_of("/\\");
    return (pos == std::string::npos) ? path : path.substr(pos + 1);
}

std::set<std::string> ParseAllowedModules(std::string const& csv)
{
    std::set<std::string> allowed;
    size_t start = 0;
    while (start <= csv.size())
    {
        size_t comma = csv.find(',', start);
        std::string token = (comma == std::string::npos) ? csv.substr(start) : csv.substr(start, comma - start);
        token = TrimAscii(token);
        if (!token.empty())
            allowed.insert(std::move(token));
        if (comma == std::string::npos)
            break;
        start = comma + 1;
    }
    return allowed;
}

bool IsRollbackFilename(std::string const& fileName)
{
    return ToLowerAscii(BaseNamePosix(fileName)).find("rollback") != std::string::npos;
}

bool IsSqlIdentChar(unsigned char c)
{
    return std::isalnum(c) != 0 || c == '_' || c == '$';
}

bool ContainsDangerousAutoSql(std::string const& stmt)
{
    size_t i = 0;
    bool inLineComment = false;
    bool inBlockComment = false;
    bool inConditionalComment = false;
    char quote = '\0';
    std::string prevToken;

    while (i < stmt.size())
    {
        char c = stmt[i];
        char next = (i + 1 < stmt.size()) ? stmt[i + 1] : '\0';

        if (inLineComment)
        {
            if (c == '\n')
                inLineComment = false;
            ++i;
            continue;
        }

        if (inBlockComment)
        {
            if (c == '*' && next == '/')
            {
                inBlockComment = false;
                i += 2;
            }
            else
            {
                ++i;
            }
            continue;
        }

        if (quote != '\0')
        {
            if (c == '\\' && quote != '`' && i + 1 < stmt.size())
            {
                i += 2;
                continue;
            }
            if (c == quote)
            {
                if (next == quote)
                {
                    i += 2;
                    continue;
                }
                quote = '\0';
            }
            ++i;
            continue;
        }

        if (inConditionalComment && c == '*' && next == '/')
        {
            inConditionalComment = false;
            i += 2;
            continue;
        }

        if (c == '-' && next == '-' &&
            (i + 2 >= stmt.size() || stmt[i + 2] == ' ' || stmt[i + 2] == '\t' ||
             stmt[i + 2] == '\r' || stmt[i + 2] == '\n'))
        {
            inLineComment = true;
            i += 2;
            continue;
        }

        if (c == '#')
        {
            inLineComment = true;
            ++i;
            continue;
        }

        if (c == '/' && next == '*')
        {
            if (i + 2 < stmt.size() && stmt[i + 2] == '!')
            {
                inConditionalComment = true;
                i += 3;
                while (i < stmt.size() && std::isdigit(static_cast<unsigned char>(stmt[i])))
                    ++i;
            }
            else
            {
                inBlockComment = true;
                i += 2;
            }
            continue;
        }

        if (c == '\'' || c == '"' || c == '`')
        {
            prevToken.clear();
            quote = c;
            ++i;
            continue;
        }

        unsigned char uc = static_cast<unsigned char>(c);
        if (std::isspace(uc))
        {
            ++i;
            continue;
        }

        if (IsSqlIdentChar(uc))
        {
            size_t start = i;
            ++i;
            while (i < stmt.size() && IsSqlIdentChar(static_cast<unsigned char>(stmt[i])))
                ++i;
            std::string token = ToLowerAscii(stmt.substr(start, i - start));
            if (prevToken == "drop" && (token == "database" || token == "schema"))
                return true;
            prevToken = std::move(token);
            continue;
        }

        prevToken.clear();
        ++i;
    }

    return false;
}

std::string TrimSqlWhitespace(std::string const& s)
{
    return TrimAscii(s);
}

struct JsonValue
{
    enum Type
    {
        Null,
        Bool,
        Number,
        String,
        Array,
        Object
    };

    Type type = Null;
    bool boolVal = false;
    std::string stringVal;
    std::vector<JsonValue> arrayVal;
    std::map<std::string, JsonValue> objectVal;
};

JsonValue const* GetJsonMember(JsonValue const& obj, char const* key)
{
    if (obj.type != JsonValue::Object)
        return nullptr;
    std::map<std::string, JsonValue>::const_iterator it = obj.objectVal.find(key);
    return (it == obj.objectVal.end()) ? nullptr : &it->second;
}

class MiniJsonParser
{
public:
    explicit MiniJsonParser(std::string input)
        : m_input(std::move(input)), m_pos(0)
    {
        if (m_input.size() >= 3 &&
            static_cast<unsigned char>(m_input[0]) == 0xEF &&
            static_cast<unsigned char>(m_input[1]) == 0xBB &&
            static_cast<unsigned char>(m_input[2]) == 0xBF)
        {
            m_pos = 3;
        }
    }

    bool Parse(JsonValue& out, std::string& error)
    {
        SkipWhitespace();
        if (!ParseValue(out, 0, error))
            return false;
        SkipWhitespace();
        if (m_pos != m_input.size())
        {
            error = "trailing garbage after JSON value";
            return false;
        }
        return true;
    }

private:
    static int const kMaxDepth = 32;

    std::string m_input;
    size_t m_pos;

    void SkipWhitespace()
    {
        while (m_pos < m_input.size())
        {
            char c = m_input[m_pos];
            if (c == ' ' || c == '\t' || c == '\r' || c == '\n')
                ++m_pos;
            else
                break;
        }
    }

    static void AppendUtf8(std::string& out, uint32 cp)
    {
        if (cp <= 0x7Fu)
        {
            out.push_back(static_cast<char>(cp));
        }
        else if (cp <= 0x7FFu)
        {
            out.push_back(static_cast<char>(0xC0u | (cp >> 6)));
            out.push_back(static_cast<char>(0x80u | (cp & 0x3Fu)));
        }
        else if (cp <= 0xFFFFu)
        {
            out.push_back(static_cast<char>(0xE0u | (cp >> 12)));
            out.push_back(static_cast<char>(0x80u | ((cp >> 6) & 0x3Fu)));
            out.push_back(static_cast<char>(0x80u | (cp & 0x3Fu)));
        }
        else if (cp <= 0x10FFFFu)
        {
            out.push_back(static_cast<char>(0xF0u | (cp >> 18)));
            out.push_back(static_cast<char>(0x80u | ((cp >> 12) & 0x3Fu)));
            out.push_back(static_cast<char>(0x80u | ((cp >> 6) & 0x3Fu)));
            out.push_back(static_cast<char>(0x80u | (cp & 0x3Fu)));
        }
    }

    bool ParseHex4(uint32& out)
    {
        if (m_pos + 4 > m_input.size())
            return false;
        uint32 value = 0;
        for (int k = 0; k < 4; ++k)
        {
            unsigned char c = static_cast<unsigned char>(m_input[m_pos + static_cast<size_t>(k)]);
            value <<= 4;
            if (c >= '0' && c <= '9')
                value |= static_cast<uint32>(c - '0');
            else if (c >= 'a' && c <= 'f')
                value |= static_cast<uint32>(10 + (c - 'a'));
            else if (c >= 'A' && c <= 'F')
                value |= static_cast<uint32>(10 + (c - 'A'));
            else
                return false;
        }
        m_pos += 4;
        out = value;
        return true;
    }

    bool ParseString(std::string& out, std::string& error)
    {
        out.clear();
        if (m_pos >= m_input.size() || m_input[m_pos] != '"')
        {
            error = "expected opening quote for JSON string";
            return false;
        }
        ++m_pos;

        while (m_pos < m_input.size())
        {
            char c = m_input[m_pos++];
            if (c == '"')
                return true;
            if (static_cast<unsigned char>(c) < 0x20u)
            {
                error = "unescaped control character in JSON string";
                return false;
            }
            if (c != '\\')
            {
                out.push_back(c);
                continue;
            }
            if (m_pos >= m_input.size())
            {
                error = "unterminated escape sequence in JSON string";
                return false;
            }
            char esc = m_input[m_pos++];
            switch (esc)
            {
                case '"':  out.push_back('"');  break;
                case '\\': out.push_back('\\'); break;
                case '/':  out.push_back('/');  break;
                case 'b':  out.push_back('\b'); break;
                case 'f':  out.push_back('\f'); break;
                case 'n':  out.push_back('\n'); break;
                case 'r':  out.push_back('\r'); break;
                case 't':  out.push_back('\t'); break;
                case 'u':
                {
                    uint32 cp = 0;
                    if (!ParseHex4(cp))
                    {
                        error = "invalid \\u escape sequence in JSON string";
                        return false;
                    }
                    if (cp >= 0xD800u && cp <= 0xDBFFu)
                    {
                        if (m_pos + 2 > m_input.size() || m_input[m_pos] != '\\' || m_input[m_pos + 1] != 'u')
                        {
                            error = "unpaired high surrogate in JSON string";
                            return false;
                        }
                        m_pos += 2;
                        uint32 low = 0;
                        if (!ParseHex4(low) || low < 0xDC00u || low > 0xDFFFu)
                        {
                            error = "invalid low surrogate in JSON string";
                            return false;
                        }
                        cp = 0x10000u + (((cp - 0xD800u) << 10) | (low - 0xDC00u));
                    }
                    else if (cp >= 0xDC00u && cp <= 0xDFFFu)
                    {
                        error = "unexpected low surrogate in JSON string";
                        return false;
                    }
                    AppendUtf8(out, cp);
                    break;
                }
                default:
                    error = "invalid escape character in JSON string";
                    return false;
            }
        }

        error = "unterminated JSON string";
        return false;
    }

    bool ParseNumber(std::string& error)
    {
        if (m_pos < m_input.size() && m_input[m_pos] == '-')
            ++m_pos;

        if (m_pos >= m_input.size())
        {
            error = "unexpected end of input in JSON number";
            return false;
        }

        if (m_input[m_pos] == '0')
        {
            ++m_pos;
        }
        else if (m_input[m_pos] >= '1' && m_input[m_pos] <= '9')
        {
            ++m_pos;
            while (m_pos < m_input.size() && m_input[m_pos] >= '0' && m_input[m_pos] <= '9')
                ++m_pos;
        }
        else
        {
            error = "invalid JSON number";
            return false;
        }

        if (m_pos < m_input.size() && m_input[m_pos] == '.')
        {
            ++m_pos;
            if (m_pos >= m_input.size() || m_input[m_pos] < '0' || m_input[m_pos] > '9')
            {
                error = "invalid fraction in JSON number";
                return false;
            }
            while (m_pos < m_input.size() && m_input[m_pos] >= '0' && m_input[m_pos] <= '9')
                ++m_pos;
        }

        if (m_pos < m_input.size() && (m_input[m_pos] == 'e' || m_input[m_pos] == 'E'))
        {
            ++m_pos;
            if (m_pos < m_input.size() && (m_input[m_pos] == '+' || m_input[m_pos] == '-'))
                ++m_pos;
            if (m_pos >= m_input.size() || m_input[m_pos] < '0' || m_input[m_pos] > '9')
            {
                error = "invalid exponent in JSON number";
                return false;
            }
            while (m_pos < m_input.size() && m_input[m_pos] >= '0' && m_input[m_pos] <= '9')
                ++m_pos;
        }

        return true;
    }

    bool ParseLiteral(char const* lit, std::string& error)
    {
        size_t len = std::strlen(lit);
        if (m_pos + len > m_input.size() || m_input.compare(m_pos, len, lit) != 0)
        {
            error = "invalid JSON literal";
            return false;
        }
        m_pos += len;
        return true;
    }

    bool ParseArray(JsonValue& out, int depth, std::string& error)
    {
        if (depth >= kMaxDepth)
        {
            error = "JSON nesting depth exceeded";
            return false;
        }
        out.type = JsonValue::Array;
        out.arrayVal.clear();
        ++m_pos; // '['
        SkipWhitespace();
        if (m_pos < m_input.size() && m_input[m_pos] == ']')
        {
            ++m_pos;
            return true;
        }

        for (;;)
        {
            JsonValue elem;
            if (!ParseValue(elem, depth + 1, error))
                return false;
            out.arrayVal.push_back(std::move(elem));
            SkipWhitespace();
            if (m_pos >= m_input.size())
            {
                error = "unterminated JSON array";
                return false;
            }
            if (m_input[m_pos] == ']')
            {
                ++m_pos;
                return true;
            }
            if (m_input[m_pos] != ',')
            {
                error = "expected ',' or ']' in JSON array";
                return false;
            }
            ++m_pos;
            SkipWhitespace();
        }
    }

    bool ParseObject(JsonValue& out, int depth, std::string& error)
    {
        if (depth >= kMaxDepth)
        {
            error = "JSON nesting depth exceeded";
            return false;
        }
        out.type = JsonValue::Object;
        out.objectVal.clear();
        ++m_pos; // '{'
        SkipWhitespace();
        if (m_pos < m_input.size() && m_input[m_pos] == '}')
        {
            ++m_pos;
            return true;
        }

        for (;;)
        {
            std::string key;
            if (!ParseString(key, error))
                return false;
            SkipWhitespace();
            if (m_pos >= m_input.size() || m_input[m_pos] != ':')
            {
                error = "expected ':' after key in JSON object";
                return false;
            }
            ++m_pos;
            SkipWhitespace();
            JsonValue val;
            if (!ParseValue(val, depth + 1, error))
                return false;
            out.objectVal[std::move(key)] = std::move(val);
            SkipWhitespace();
            if (m_pos >= m_input.size())
            {
                error = "unterminated JSON object";
                return false;
            }
            if (m_input[m_pos] == '}')
            {
                ++m_pos;
                return true;
            }
            if (m_input[m_pos] != ',')
            {
                error = "expected ',' or '}' in JSON object";
                return false;
            }
            ++m_pos;
            SkipWhitespace();
        }
    }

    bool ParseValue(JsonValue& out, int depth, std::string& error)
    {
        SkipWhitespace();
        if (m_pos >= m_input.size())
        {
            error = "unexpected end of JSON input";
            return false;
        }

        char c = m_input[m_pos];
        if (c == '{')
            return ParseObject(out, depth, error);
        if (c == '[')
            return ParseArray(out, depth, error);
        if (c == '"')
        {
            out.type = JsonValue::String;
            return ParseString(out.stringVal, error);
        }
        if (c == 't')
        {
            if (!ParseLiteral("true", error))
                return false;
            out.type = JsonValue::Bool;
            out.boolVal = true;
            return true;
        }
        if (c == 'f')
        {
            if (!ParseLiteral("false", error))
                return false;
            out.type = JsonValue::Bool;
            out.boolVal = false;
            return true;
        }
        if (c == 'n')
        {
            if (!ParseLiteral("null", error))
                return false;
            out.type = JsonValue::Null;
            return true;
        }
        if (c == '-' || (c >= '0' && c <= '9'))
        {
            if (!ParseNumber(error))
                return false;
            out.type = JsonValue::Number;
            return true;
        }

        error = "unexpected character in JSON input";
        return false;
    }
};

std::string NormalizeTortoiseBotsDbLabel(std::string const& db)
{
    std::string lower = ToLowerAscii(db);
    if (lower == "world")
        return "world";
    if (lower == "character" || lower == "characters")
        return "character";
    return {};
}

bool LoadTortoiseBotsSkipSets(std::string const& moduleDir,
    std::map<std::string, std::set<std::string>>& skipsByDb,
    std::string& errorOut)
{
    skipsByDb.clear();
    errorOut.clear();

    std::string const manifestPath = moduleDir + "/data/vmangos/manifest.json";
    std::ifstream manifestIn(manifestPath, std::ios::in | std::ios::binary);
    if (!manifestIn)
    {
        errorOut = "could not open " + manifestPath;
        return false;
    }

    std::ostringstream manifestBuf;
    manifestBuf << manifestIn.rdbuf();
    JsonValue manifestRoot;
    MiniJsonParser manifestParser(manifestBuf.str());
    std::string parseError;
    if (!manifestParser.Parse(manifestRoot, parseError))
    {
        errorOut = "malformed " + manifestPath + ": " + parseError;
        return false;
    }
    if (manifestRoot.type != JsonValue::Object)
    {
        errorOut = manifestPath + " root must be a JSON object";
        return false;
    }

    JsonValue const* filesVal = GetJsonMember(manifestRoot, "files");
    if (!filesVal || filesVal->type != JsonValue::Array)
    {
        errorOut = manifestPath + " missing required 'files' array";
        return false;
    }

    for (size_t idx = 0; idx < filesVal->arrayVal.size(); ++idx)
    {
        JsonValue const& entry = filesVal->arrayVal[idx];
        if (entry.type != JsonValue::Object)
        {
            errorOut = manifestPath + " contains a non-object entry in 'files'";
            return false;
        }

        JsonValue const* statusVal = GetJsonMember(entry, "status");
        if (!statusVal)
            continue;
        if (statusVal->type != JsonValue::String)
        {
            errorOut = manifestPath + " contains non-string 'status' in 'files'";
            return false;
        }
        if (statusVal->stringVal != "skipped")
            continue;

        JsonValue const* dbVal = GetJsonMember(entry, "database");
        if (!dbVal || dbVal->type != JsonValue::String)
        {
            errorOut = manifestPath + " skipped entry missing string 'database'";
            return false;
        }
        std::string const dbLabel = NormalizeTortoiseBotsDbLabel(dbVal->stringVal);
        if (dbLabel.empty())
        {
            errorOut = manifestPath + " skipped entry has unsupported database '" + dbVal->stringVal + "'";
            return false;
        }

        JsonValue const* sourceNameVal = GetJsonMember(entry, "source_name");
        JsonValue const* pathVal = GetJsonMember(entry, "path");
        bool addedAny = false;
        if (sourceNameVal && sourceNameVal->type == JsonValue::String && !sourceNameVal->stringVal.empty())
        {
            skipsByDb[dbLabel].insert(sourceNameVal->stringVal);
            addedAny = true;
        }
        if (pathVal && pathVal->type == JsonValue::String && !pathVal->stringVal.empty())
        {
            skipsByDb[dbLabel].insert(BaseNamePosix(pathVal->stringVal));
            addedAny = true;
        }
        if (!addedAny)
        {
            errorOut = manifestPath + " skipped entry missing 'source_name' and 'path'";
            return false;
        }
    }

    std::string const baselinePath = moduleDir + "/data/vmangos/baseline.json";
    if (FileExists(baselinePath))
    {
        std::ifstream baselineIn(baselinePath, std::ios::in | std::ios::binary);
        if (!baselineIn)
        {
            errorOut = "could not open " + baselinePath;
            return false;
        }

        std::ostringstream baselineBuf;
        baselineBuf << baselineIn.rdbuf();
        JsonValue baselineRoot;
        MiniJsonParser baselineParser(baselineBuf.str());
        if (!baselineParser.Parse(baselineRoot, parseError))
        {
            errorOut = "malformed " + baselinePath + ": " + parseError;
            return false;
        }
        if (baselineRoot.type != JsonValue::Object)
        {
            errorOut = baselinePath + " root must be a JSON object";
            return false;
        }

        auto loadBaselineSkipKeys = [&](char const* key, char const* dbLabel) -> bool
        {
            JsonValue const* skipObj = GetJsonMember(baselineRoot, key);
            if (!skipObj)
                return true;
            if (skipObj->type != JsonValue::Object)
            {
                errorOut = baselinePath + " field '" + key + "' must be a JSON object";
                return false;
            }
            for (std::map<std::string, JsonValue>::const_iterator it = skipObj->objectVal.begin();
                 it != skipObj->objectVal.end(); ++it)
            {
                if (!it->first.empty())
                    skipsByDb[dbLabel].insert(it->first);
            }
            return true;
        };

        if (!loadBaselineSkipKeys("skip_world_migrations", "world") ||
            !loadBaselineSkipKeys("skip_character_migrations", "character"))
            return false;
    }

    return true;
}

bool StartsWithCaseInsensitive(std::string const& value, size_t pos, char const* prefix)
{
    size_t len = std::strlen(prefix);
    if (pos + len > value.size())
        return false;
    for (size_t i = 0; i < len; ++i)
    {
        if (std::tolower(static_cast<unsigned char>(value[pos + i])) !=
            std::tolower(static_cast<unsigned char>(prefix[i])))
            return false;
    }
    return true;
}

std::vector<std::string> SplitSqlStatements(std::string const& content)
{
    std::vector<std::string> statements;
    std::string current;
    std::string delimiter = ";";
    size_t i = 0;

    if (content.size() >= 3 &&
        static_cast<unsigned char>(content[0]) == 0xEF &&
        static_cast<unsigned char>(content[1]) == 0xBB &&
        static_cast<unsigned char>(content[2]) == 0xBF)
    {
        i = 3;
    }

    bool inLineComment = false;
    bool inBlockComment = false;
    bool inConditionalComment = false;
    char quote = '\0';

    while (i < content.size())
    {
        char c = content[i];
        char next = (i + 1 < content.size()) ? content[i + 1] : '\0';

        if (inLineComment)
        {
            if (c == '\n')
            {
                inLineComment = false;
                current.push_back(c);
            }
            ++i;
            continue;
        }

        if (inBlockComment)
        {
            if (c == '*' && next == '/')
            {
                inBlockComment = false;
                i += 2;
            }
            else
                ++i;
            continue;
        }

        if (quote != '\0')
        {
            current.push_back(c);
            if (c == '\\' && quote != '`' && i + 1 < content.size())
            {
                current.push_back(next);
                i += 2;
                continue;
            }
            if (c == quote)
            {
                if (next == quote)
                {
                    current.push_back(next);
                    i += 2;
                    continue;
                }
                quote = '\0';
            }
            ++i;
            continue;
        }

        if (inConditionalComment)
        {
            current.push_back(c);
            if (c == '*' && next == '/')
            {
                current.push_back(next);
                inConditionalComment = false;
                i += 2;
            }
            else if (c == '\'' || c == '"' || c == '`')
            {
                quote = c;
                ++i;
            }
            else
                ++i;
            continue;
        }

        // DELIMITER directives are recognized at the start of a line, when no
        // partial statement is pending (the same rule as the mysql client).
        if ((c == 'd' || c == 'D') && TrimSqlWhitespace(current).empty() &&
            StartsWithCaseInsensitive(content, i, "delimiter"))
        {
            size_t lineStart = (i == 0) ? 0 : content.rfind('\n', i - 1);
            lineStart = (lineStart == std::string::npos) ? 0 : lineStart + 1;
            bool whitespaceOnlyPrefix = true;
            for (size_t j = lineStart; j < i; ++j)
            {
                if (!std::isspace(static_cast<unsigned char>(content[j])))
                {
                    whitespaceOnlyPrefix = false;
                    break;
                }
            }

            size_t afterKeyword = i + 9;
            if (whitespaceOnlyPrefix && afterKeyword < content.size() &&
                (content[afterKeyword] == ' ' || content[afterKeyword] == '\t'))
            {
                size_t lineEnd = content.find_first_of("\r\n", afterKeyword);
                if (lineEnd == std::string::npos)
                    lineEnd = content.size();
                std::string directive = TrimSqlWhitespace(content.substr(afterKeyword, lineEnd - afterKeyword));
                size_t tokenEnd = directive.find_first_of(" \t");
                if (tokenEnd != std::string::npos)
                    directive = directive.substr(0, tokenEnd);
                if (!directive.empty())
                    delimiter = directive;
                current.clear();
                i = lineEnd;
                if (i < content.size() && content[i] == '\r')
                    ++i;
                if (i < content.size() && content[i] == '\n')
                    ++i;
                continue;
            }
        }

        if (c == '-' && next == '-' &&
            (i + 2 >= content.size() || content[i + 2] == ' ' || content[i + 2] == '\t' ||
             content[i + 2] == '\r' || content[i + 2] == '\n'))
        {
            inLineComment = true;
            i += 2;
            continue;
        }

        if (c == '#')
        {
            inLineComment = true;
            ++i;
            continue;
        }

        if (c == '/' && next == '*')
        {
            if (i + 2 < content.size() && content[i + 2] == '!')
            {
                inConditionalComment = true;
                current.push_back(c);
                current.push_back(next);
            }
            else
            {
                inBlockComment = true;
                current.push_back(' ');
            }
            i += 2;
            continue;
        }

        if (c == '\'' || c == '"' || c == '`')
        {
            quote = c;
            current.push_back(c);
            ++i;
            continue;
        }

        if (!delimiter.empty() && content.compare(i, delimiter.size(), delimiter) == 0)
        {
            std::string stmt = TrimSqlWhitespace(current);
            if (!stmt.empty())
                statements.push_back(std::move(stmt));
            current.clear();
            i += delimiter.size();
            continue;
        }

        current.push_back(c);
        ++i;
    }

    std::string tail = TrimSqlWhitespace(current);
    if (!tail.empty())
        statements.push_back(std::move(tail));

    return statements;
}

std::string ResolveMigrationsDir()
{
    std::string configured = sConfig.GetStringDefault("Database.AutoUpdate.MigrationsDir", "");
    if (!configured.empty())
        return IsDirectory(configured) ? configured : std::string();

    for (char const* candidate : { "sql/migrations", "../sql/migrations", "../../sql/migrations" })
    {
        if (IsDirectory(candidate))
            return candidate;
    }
    return {};
}

std::string MigrationSuffixForDatabase(std::string const& name)
{
    if (name == "World")
        return "world";
    if (name == "Character")
        return "characters";
    if (name == "Login")
        return "logon";
    if (name == "Logs")
        return "logs";
    return {};
}
}

bool StartDB(const std::string& name, DatabaseType& database, char const** migrations)
{
    // Get database info from configuration file
    std::string dbstring = sConfig.GetStringDefault((name + "Database.Info").c_str(), "");
    int nConnections = sConfig.GetIntDefault((name + "Database.Connections").c_str(), 1);
    int nAsyncConnections = sConfig.GetIntDefault((name + "Database.WorkerThreads").c_str(), 1);
    if (dbstring.empty())
    {
        sLog.Out(LOG_BASIC, LOG_LVL_ERROR, "%s database not specified in configuration file", name.c_str());
        return false;
    }

    // Remove password from DB string for log output
    // format: 127.0.0.1;3306;mangos;mangos;characters
    // In a properly formatted string, token 4 is the password
    std::string dbStringLog = dbstring;

    if (std::count(dbStringLog.begin(), dbStringLog.end(), ';') == 4)
    {
        // Have correct number of tokens, can replace
        std::string::iterator start = dbStringLog.end(), end = dbStringLog.end();

        int occurrence = 0;
        for (std::string::iterator itr = dbStringLog.begin(); itr != dbStringLog.end(); ++itr)
        {
            if (*itr == ';')
                ++occurrence;

            if (occurrence == 3 && start == dbStringLog.end())
                start = ++itr;
            else if (occurrence == 4 && end == dbStringLog.end())
                end = itr;

            if (start != dbStringLog.end() && end != dbStringLog.end())
                break;
        }

        dbStringLog.replace(start, end, "*");
    }
    else
    {
        sLog.Out(LOG_BASIC, LOG_LVL_ERROR, "Incorrectly formatted database connection string for database %s", name.c_str());
        return false;
    }

    sLog.Out(LOG_BASIC, LOG_LVL_MINIMAL, "%s Database: %s, sync threads: %i, workers: %i", name.c_str(), dbStringLog.c_str(), nConnections, nAsyncConnections);

    // Initialise the world database
    if (!database.Initialize(dbstring.c_str(), nConnections, nAsyncConnections))
    {
        sLog.Out(LOG_BASIC, LOG_LVL_ERROR, "Cannot connect to world database %s", name.c_str());
        return false;
    }

    if (sConfig.GetBoolDefault("Database.AutoUpdate.Migrations.Enabled", false))
    {
        bool const dryRun = sConfig.GetBoolDefault("Database.AutoUpdate.DryRun", false);
        std::vector<std::string> missingMigrations;
        if (!database.GetMissingRequiredMigrations(migrations, missingMigrations))
        {
            sLog.Out(LOG_BASIC, LOG_LVL_ERROR, "[MigrationSQL] Could not inspect migration state for %s database.", name.c_str());
            return false;
        }

        if (!missingMigrations.empty())
        {
            std::string const migrationsDir = ResolveMigrationsDir();
            std::string const suffix = MigrationSuffixForDatabase(name);
            if (migrationsDir.empty() || suffix.empty())
            {
                sLog.Out(LOG_BASIC, LOG_LVL_ERROR,
                    "[MigrationSQL] Database.AutoUpdate.Migrations.Enabled is set, but no core migrations directory was found for %s database.",
                    name.c_str());
                return false;
            }

            for (std::string const& migrationId : missingMigrations)
            {
                std::string const fileName = migrationId + "_" + suffix + ".sql";
                if (IsRollbackFilename(fileName))
                {
                    sLog.Out(LOG_BASIC, LOG_LVL_ERROR,
                        "[MigrationSQL] Refusing rollback migration file %s (%s).",
                        fileName.c_str(), name.c_str());
                    return false;
                }

                std::string const filePath = migrationsDir + "/" + fileName;
                std::ifstream in(filePath, std::ios::in | std::ios::binary);
                if (!in)
                {
                    sLog.Out(LOG_BASIC, LOG_LVL_ERROR, "[MigrationSQL] Could not open %s", filePath.c_str());
                    return false;
                }

                std::ostringstream buffer;
                buffer << in.rdbuf();
                std::vector<std::string> statements = SplitSqlStatements(buffer.str());

                for (std::string const& stmt : statements)
                {
                    if (ContainsDangerousAutoSql(stmt))
                    {
                        sLog.Out(LOG_BASIC, LOG_LVL_ERROR,
                            "[MigrationSQL] Refusing %s (%s): contains forbidden DROP DATABASE/DROP SCHEMA statement.",
                            filePath.c_str(), name.c_str());
                        return false;
                    }
                }

                if (dryRun)
                {
                    sLog.Out(LOG_BASIC, LOG_LVL_MINIMAL,
                        ">> [MigrationSQL][DRY-RUN] Would apply %s_%s.sql (%s, %u statements)",
                        migrationId.c_str(), suffix.c_str(), name.c_str(), static_cast<uint32>(statements.size()));
                    continue;
                }

                uint32 executedCount = 0;
                for (std::string const& stmt : statements)
                {
                    if (!database.DirectExecute(stmt))
                    {
                        sLog.Out(LOG_BASIC, LOG_LVL_ERROR, "[MigrationSQL] Failed applying %s (%s): %s",
                            filePath.c_str(), name.c_str(), stmt.substr(0, std::min<size_t>(stmt.size(), 160)).c_str());
                        return false;
                    }
                    ++executedCount;
                }

                std::string escapedId = migrationId;
                database.escape_string(escapedId);
                if (!database.DirectPExecute("INSERT IGNORE INTO `migrations` (`id`) VALUES ('%s')", escapedId.c_str()))
                {
                    sLog.Out(LOG_BASIC, LOG_LVL_ERROR,
                        "[MigrationSQL] Could not record %s (%s). SQL ran but registration failed.",
                        migrationId.c_str(), name.c_str());
                    return false;
                }

                sLog.Out(LOG_BASIC, LOG_LVL_MINIMAL, ">> [MigrationSQL] Applied %s_%s.sql (%s, %u statements)",
                    migrationId.c_str(), suffix.c_str(), name.c_str(), executedCount);
            }
        }
    }

    return database.CheckRequiredMigrations(migrations);
}
// Initialize connection to the databases
bool Master::_StartDB()
{
    // Get the realm Id from the configuration file
    realmID = sConfig.GetIntDefault("RealmID", 0);
    if (!realmID)
    {
        sLog.Out(LOG_BASIC, LOG_LVL_ERROR, "Realm ID not defined in configuration file");
        return false;
    }

    if (!StartDB("World", WorldDatabase, MIGRATIONS_WORLD) ||
        !StartDB("Character", CharacterDatabase, MIGRATIONS_CHARACTERS) ||
        !StartDB("Login", LoginDatabase, MIGRATIONS_LOGON) ||
        !StartDB("Logs", LogsDatabase, MIGRATIONS_LOGS))
    {
        WorldDatabase.HaltDelayThread();
        CharacterDatabase.HaltDelayThread();
        LoginDatabase.HaltDelayThread();
        LogsDatabase.HaltDelayThread();
        return false;
    }

    if (sConfig.GetBoolDefault("Database.AutoUpdate.Enabled", false))
    {
        auto isDirectory = [](std::string const& path) -> bool
        {
#ifdef _WIN32
            DWORD attrs = GetFileAttributesA(path.c_str());
            return attrs != INVALID_FILE_ATTRIBUTES && (attrs & FILE_ATTRIBUTE_DIRECTORY) != 0;
#else
            struct stat st {};
            return stat(path.c_str(), &st) == 0 && S_ISDIR(st.st_mode);
#endif
        };

        auto listEntries = [](std::string const& dir, bool wantDirs, char const* extFilter) -> std::vector<std::string>
        {
            std::vector<std::string> out;
#ifdef _WIN32
            WIN32_FIND_DATAA fd {};
            HANDLE h = FindFirstFileA((dir + "/*").c_str(), &fd);
            if (h == INVALID_HANDLE_VALUE)
                return out;
            do
            {
                std::string name(fd.cFileName);
                if (name == "." || name == "..")
                    continue;
                bool isDir = (fd.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) != 0;
                if (wantDirs != isDir)
                    continue;
                if (extFilter)
                {
                    size_t extLen = std::strlen(extFilter);
                    if (name.size() < extLen || name.compare(name.size() - extLen, extLen, extFilter) != 0)
                        continue;
                }
                out.push_back(std::move(name));
            } while (FindNextFileA(h, &fd));
            FindClose(h);
#else
            DIR* d = opendir(dir.c_str());
            if (!d)
                return out;
            while (struct dirent* ent = readdir(d))
            {
                std::string name(ent->d_name);
                if (name == "." || name == "..")
                    continue;
                struct stat st {};
                if (stat((dir + "/" + name).c_str(), &st) != 0)
                    continue;
                bool isDir = S_ISDIR(st.st_mode);
                if (wantDirs != isDir)
                    continue;
                if (extFilter)
                {
                    size_t extLen = std::strlen(extFilter);
                    if (name.size() < extLen || name.compare(name.size() - extLen, extLen, extFilter) != 0)
                        continue;
                }
                out.push_back(std::move(name));
            }
            closedir(d);
#endif
            std::sort(out.begin(), out.end());
            return out;
        };

        auto resolveModulesDir = [&]() -> std::string
        {
            std::string configured = sConfig.GetStringDefault("Database.AutoUpdate.ModulesDir", "");
            if (!configured.empty())
                return isDirectory(configured) ? configured : std::string();

            for (char const* candidate : { "modules", "../modules", "../../modules" })
            {
                if (isDirectory(candidate))
                    return candidate;
            }
            return {};
        };

        bool const dryRun = sConfig.GetBoolDefault("Database.AutoUpdate.DryRun", false);
        std::set<std::string> const allowedModules = ParseAllowedModules(
            sConfig.GetStringDefault("Database.AutoUpdate.AllowedModules", ""));

        std::string const modulesDir = resolveModulesDir();
        if (!modulesDir.empty())
        {
            struct DbTarget
            {
                char const* label;
                Database* db;
                std::vector<char const*> subDirs;
                bool initialized = false;
                std::set<std::pair<std::string, std::string>> applied;
            };

            DbTarget targets[] = {
                { "world", &WorldDatabase, { "world", "db-world" } },
                { "character", &CharacterDatabase, { "character", "characters", "db-characters" } },
                { "realmd", &LoginDatabase, { "realmd", "logon", "auth", "db-auth" } },
                { "logs", &LogsDatabase, { "logs" } },
            };

            auto ensureTrackingTable = [dryRun](DbTarget& target) -> bool
            {
                if (target.initialized)
                    return true;

                if (dryRun)
                {
                    std::unique_ptr<QueryResult> tableCheck(target.db->Query(
                        "SELECT 1 FROM information_schema.tables WHERE table_schema = DATABASE() AND table_name = 'module_migrations' LIMIT 1"));
                    if (!tableCheck)
                    {
                        target.initialized = true;
                        return true;
                    }
                }
                else
                {
                    if (!target.db->DirectExecute(
                        "CREATE TABLE IF NOT EXISTS `module_migrations` ("
                        "`module` varchar(128) NOT NULL,"
                        "`filename` varchar(255) NOT NULL,"
                        "`applied_at` timestamp NOT NULL DEFAULT CURRENT_TIMESTAMP,"
                        "PRIMARY KEY (`module`, `filename`)"
                        ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4"))
                    {
                        sLog.Out(LOG_BASIC, LOG_LVL_ERROR, "[ModuleSQL] Failed to create `module_migrations` in %s database.", target.label);
                        return false;
                    }
                }

                std::unique_ptr<QueryResult> res(target.db->Query("SELECT `module`, `filename` FROM `module_migrations`"));
                if (res)
                {
                    do
                    {
                        Field* fields = res->Fetch();
                        target.applied.emplace(fields[0].GetCppString(), fields[1].GetCppString());
                    } while (res->NextRow());
                }

                target.initialized = true;
                return true;
            };

            std::vector<std::string> const moduleNames = listEntries(modulesDir, true, nullptr);
            for (std::string const& modName : moduleNames)
            {
                if (!allowedModules.empty() && !allowedModules.count(modName))
                    continue;

                std::string const sqlRoot = modulesDir + "/" + modName + "/data/sql";
                if (!isDirectory(sqlRoot))
                    continue;

                std::map<std::string, std::set<std::string>> tbSkipsByDb;
                if (modName == "TortoiseBots")
                {
                    std::string tbError;
                    if (!LoadTortoiseBotsSkipSets(modulesDir + "/" + modName, tbSkipsByDb, tbError))
                    {
                        sLog.Out(LOG_BASIC, LOG_LVL_ERROR,
                            "[ModuleSQL] Skipping TortoiseBots: %s (fail-closed)", tbError.c_str());
                        continue;
                    }

                    size_t worldSkips = 0;
                    size_t charSkips = 0;
                    size_t totalSkips = 0;
                    for (std::map<std::string, std::set<std::string>>::const_iterator it = tbSkipsByDb.begin();
                         it != tbSkipsByDb.end(); ++it)
                    {
                        totalSkips += it->second.size();
                        if (it->first == "world")
                            worldSkips = it->second.size();
                        else if (it->first == "character")
                            charSkips = it->second.size();
                    }
                    sLog.Out(LOG_BASIC, LOG_LVL_MINIMAL,
                        ">> [ModuleSQL] Loaded TortoiseBots skip manifest (%u world, %u character, %u total)",
                        static_cast<uint32>(worldSkips),
                        static_cast<uint32>(charSkips),
                        static_cast<uint32>(totalSkips));
                }

                for (DbTarget& target : targets)
                {
                    std::set<std::string> const* tbSkipSet = nullptr;
                    if (modName == "TortoiseBots")
                    {
                        std::map<std::string, std::set<std::string>>::const_iterator skipIt = tbSkipsByDb.find(target.label);
                        if (skipIt != tbSkipsByDb.end())
                            tbSkipSet = &skipIt->second;
                    }

                    for (char const* subDirName : target.subDirs)
                    {
                        std::string const dbDir = sqlRoot + "/" + subDirName;
                        if (!isDirectory(dbDir))
                            continue;

                        std::vector<std::string> const sqlFiles = listEntries(dbDir, false, ".sql");
                        if (sqlFiles.empty())
                            continue;

                        for (std::string const& fileName : sqlFiles)
                        {
                            if (tbSkipSet && tbSkipSet->count(fileName))
                            {
                                sLog.Out(LOG_BASIC, LOG_LVL_MINIMAL,
                                    ">> [ModuleSQL] Skipping manifest-excluded TortoiseBots/%s/%s (%s)",
                                    subDirName, fileName.c_str(), target.label);
                                continue;
                            }

                            if (IsRollbackFilename(fileName))
                            {
                                sLog.Out(LOG_BASIC, LOG_LVL_MINIMAL,
                                    "WARNING: [ModuleSQL] Skipping rollback SQL file %s/%s/%s (%s).",
                                    modName.c_str(), subDirName, fileName.c_str(), target.label);
                                continue;
                            }

                            if (!ensureTrackingTable(target))
                            {
                                WorldDatabase.HaltDelayThread();
                                CharacterDatabase.HaltDelayThread();
                                LoginDatabase.HaltDelayThread();
                                LogsDatabase.HaltDelayThread();
                                return false;
                            }

                            if (target.applied.count({ modName, fileName }))
                                continue;

                            std::string const fullPath = dbDir + "/" + fileName;
                            std::ifstream in(fullPath, std::ios::in | std::ios::binary);
                            if (!in)
                            {
                                sLog.Out(LOG_BASIC, LOG_LVL_ERROR, "[ModuleSQL] Could not open %s", fullPath.c_str());
                                WorldDatabase.HaltDelayThread();
                                CharacterDatabase.HaltDelayThread();
                                LoginDatabase.HaltDelayThread();
                                LogsDatabase.HaltDelayThread();
                                return false;
                            }

                            std::ostringstream buffer;
                            buffer << in.rdbuf();
                            std::vector<std::string> statements = SplitSqlStatements(buffer.str());

                            for (std::string const& stmt : statements)
                            {
                                if (ContainsDangerousAutoSql(stmt))
                                {
                                    sLog.Out(LOG_BASIC, LOG_LVL_ERROR,
                                        "[ModuleSQL] Refusing %s/%s/%s (%s): contains forbidden DROP DATABASE/DROP SCHEMA statement.",
                                        modName.c_str(), subDirName, fileName.c_str(), target.label);
                                    WorldDatabase.HaltDelayThread();
                                    CharacterDatabase.HaltDelayThread();
                                    LoginDatabase.HaltDelayThread();
                                    LogsDatabase.HaltDelayThread();
                                    return false;
                                }
                            }

                            if (dryRun)
                            {
                                sLog.Out(LOG_BASIC, LOG_LVL_MINIMAL,
                                    ">> [ModuleSQL][DRY-RUN] Would apply %s/%s/%s (%s, %u statements)",
                                    modName.c_str(), subDirName, fileName.c_str(), target.label,
                                    static_cast<uint32>(statements.size()));
                                continue;
                            }

                            uint32 executedCount = 0;
                            for (std::string const& stmt : statements)
                            {
                                if (!target.db->DirectExecute(stmt.c_str()))
                                {
                                    sLog.Out(LOG_BASIC, LOG_LVL_ERROR, "[ModuleSQL] Failed applying %s/%s/%s (%s): %s",
                                        modName.c_str(), subDirName, fileName.c_str(), target.label,
                                        stmt.substr(0, std::min<size_t>(stmt.size(), 160)).c_str());
                                    WorldDatabase.HaltDelayThread();
                                    CharacterDatabase.HaltDelayThread();
                                    LoginDatabase.HaltDelayThread();
                                    LogsDatabase.HaltDelayThread();
                                    return false;
                                }
                                ++executedCount;
                            }

                            std::string escMod = modName;
                            std::string escFile = fileName;
                            target.db->escape_string(escMod);
                            target.db->escape_string(escFile);
                            if (!target.db->DirectPExecute(
                                "INSERT IGNORE INTO `module_migrations` (`module`, `filename`) VALUES ('%s', '%s')",
                                escMod.c_str(), escFile.c_str()))
                            {
                                sLog.Out(LOG_BASIC, LOG_LVL_ERROR,
                                    "[ModuleSQL] Could not record %s/%s/%s (%s). SQL ran but registration failed.",
                                    modName.c_str(), subDirName, fileName.c_str(), target.label);
                                WorldDatabase.HaltDelayThread();
                                CharacterDatabase.HaltDelayThread();
                                LoginDatabase.HaltDelayThread();
                                LogsDatabase.HaltDelayThread();
                                return false;
                            }
                            target.applied.emplace(modName, fileName);

                            sLog.Out(LOG_BASIC, LOG_LVL_MINIMAL, ">> [ModuleSQL] Applied %s/%s/%s (%s, %u statements)",
                                modName.c_str(), subDirName, fileName.c_str(), target.label, executedCount);
                        }
                    }
                }
            }
        }
    }

    // Clean the database before starting
    clearOnlineAccounts();

    // Listed offline until the world has loaded (cleared before the network
    // starts), so after a crash realmd does not send clients to a closed port.
    LoginDatabase.PExecute("UPDATE `realmlist` SET `realmflags` = `realmflags` | %u WHERE `id` = '%u'", REALM_FLAG_OFFLINE, realmID);

    sLog.Out(LOG_BASIC, LOG_LVL_MINIMAL, "");
    return true;
}

// Clear 'online' status for all accounts with characters in this realm
void Master::clearOnlineAccounts()
{
    // Cleanup online status for characters hosted at current realm
    // TODO: Only accounts with characters logged on *this* realm should have online status reset. Move the online column from 'account' to 'realmcharacters'?
    LoginDatabase.PExecute("UPDATE `account` SET `current_realm` = 0 WHERE `current_realm` = '%u'", realmID);

    CharacterDatabase.Execute("UPDATE `characters` SET `online` = 0 WHERE `online`<>0");

    // Battleground instance ids reset at server restart
    CharacterDatabase.Execute("UPDATE `character_battleground_data` SET `instance_id` = 0");
}

#include "ObjectAccessor.h"
#include "Language.h"
void CreateCrashDump()
{
#ifndef WIN32
    if (!::fork()) // Create child process
    {
        ::abort(); // Crash the app immediately
    }
#endif
}

// Handle termination signals
void Master::SigvSignalHandler()
{
    if (m_handleSigvSignals)
        _OnSignal(SIGSEGV);
    exit(1);
}

void Master::_OnSignal(int s)
{
    switch (s)
    {
        case SIGINT:
            World::StopNow(RESTART_EXIT_CODE);
            break;
        case SIGTERM:
#ifdef _WIN32
            case SIGBREAK:
#endif
            World::StopNow(SHUTDOWN_EXIT_CODE);
            break;
        case SIGSEGV:
            ::signal(SIGSEGV, nullptr);
            if (!m_handleSigvSignals)
                return;
            m_handleSigvSignals = false; // Disarm anti-crash

            sWorld.SetAnticrashRearmTimer(sWorld.getConfig(CONFIG_UINT32_ANTICRASH_REARM_TIMER));
            uint32 anticrashOptions = sWorld.getConfig(CONFIG_UINT32_ANTICRASH_OPTIONS);

            // Log crash stack
            sLog.Out(LOG_BASIC, LOG_LVL_MINIMAL, "Received SIGSEGV");
            MaNGOS::Errors::PrintStacktrace();

            if (anticrashOptions & ANTICRASH_GENERATE_COREDUMP)
                CreateCrashDump();

            if (anticrashOptions & ANTICRASH_OPTION_ANNOUNCE_PLAYERS)
            {
                if (anticrashOptions & ANTICRASH_OPTION_SAVEALL)
                    sWorld.SendWorldText(LANG_SYSTEMMESSAGE, "Server has crashed. Now saving online players ...");
                else
                    sWorld.SendWorldText(LANG_SYSTEMMESSAGE, "Crash server occurred :(");

                std::this_thread::sleep_for(std::chrono::milliseconds(500));
            }

            if (anticrashOptions & ANTICRASH_OPTION_SAVEALL)
            {
                CharacterDatabase.ThreadStart();
                sObjectAccessor.SaveAllPlayers();
                std::this_thread::sleep_for(std::chrono::seconds(25));
            }

            sLog.Out(LOG_BASIC, LOG_LVL_MINIMAL, "Terminating after SIGSEGV handling");
            std::abort();
            return;
    }

    ::signal(s, _OnSignal);
}

void Master::_HookSignals()
{
    ::signal(SIGINT, _OnSignal);
    ::signal(SIGTERM, _OnSignal);
    ::signal(SIGSEGV, _OnSignal);
#ifdef _WIN32
    ::signal(SIGBREAK, _OnSignal);
#endif
    ArmAnticrash();
}

void Master::ArmAnticrash()
{
    //::signal(SIGSEGV, _OnSignal);
    m_handleSigvSignals = true;
}

// Unhook the signals before leaving
void Master::_UnhookSignals()
{
    ::signal(SIGINT, nullptr);
    ::signal(SIGTERM, nullptr);
    ::signal(SIGSEGV, nullptr);
#ifdef _WIN32
    ::signal(SIGBREAK, nullptr);
#endif
    m_handleSigvSignals = false;
}
