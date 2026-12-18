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

std::string TrimSqlWhitespace(std::string const& s)
{
    size_t start = 0;
    while (start < s.size() && std::isspace(static_cast<unsigned char>(s[start])))
        ++start;
    size_t end = s.size();
    while (end > start && std::isspace(static_cast<unsigned char>(s[end - 1])))
        --end;
    return s.substr(start, end - start);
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

        if (inBlockComment || inConditionalComment)
        {
            if (inConditionalComment)
                current.push_back(c);
            if (inBlockComment && c == '*' && next == '/')
            {
                inBlockComment = false;
                i += 2;
            }
            else if (inConditionalComment && c == '*' && next == '/')
            {
                current.push_back(next);
                inConditionalComment = false;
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
                std::string const filePath = migrationsDir + "/" + migrationId + "_" + suffix + ".sql";
                std::ifstream in(filePath, std::ios::in | std::ios::binary);
                if (!in)
                {
                    sLog.Out(LOG_BASIC, LOG_LVL_ERROR, "[MigrationSQL] Could not open %s", filePath.c_str());
                    return false;
                }

                std::ostringstream buffer;
                buffer << in.rdbuf();
                std::vector<std::string> statements = SplitSqlStatements(buffer.str());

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

        auto trim = [](std::string const& s) -> std::string
        {
            size_t start = 0;
            while (start < s.size() && std::isspace(static_cast<unsigned char>(s[start])))
                ++start;
            size_t end = s.size();
            while (end > start && std::isspace(static_cast<unsigned char>(s[end - 1])))
                --end;
            return s.substr(start, end - start);
        };

        auto splitSqlStatements = [&](std::string const& content) -> std::vector<std::string>
        {
            std::vector<std::string> statements;
            std::string current;
            size_t i = 0;
            if (content.size() >= 3 &&
                static_cast<unsigned char>(content[0]) == 0xEF &&
                static_cast<unsigned char>(content[1]) == 0xBB &&
                static_cast<unsigned char>(content[2]) == 0xBF)
            {
                i = 3;
            }

            char quote = '\0';
            bool inLineComment = false;
            bool inBlockComment = false;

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
                    {
                        ++i;
                    }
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

                if (c == '/' && next == '*' && !(i + 2 < content.size() && content[i + 2] == '!'))
                {
                    inBlockComment = true;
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

                if (c == ';')
                {
                    std::string stmt = trim(current);
                    if (!stmt.empty())
                        statements.push_back(std::move(stmt));
                    current.clear();
                    ++i;
                    continue;
                }

                current.push_back(c);
                ++i;
            }

            std::string tail = trim(current);
            if (!tail.empty())
                statements.push_back(std::move(tail));

            return statements;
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

            auto ensureTrackingTable = [](DbTarget& target) -> bool
            {
                if (target.initialized)
                    return true;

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
                if (modName == "TortoiseBots")
                    continue;
                std::string const sqlRoot = modulesDir + "/" + modName + "/data/sql";
                if (!isDirectory(sqlRoot))
                    continue;

                for (DbTarget& target : targets)
                {
                    for (char const* subDirName : target.subDirs)
                    {
                        std::string const dbDir = sqlRoot + "/" + subDirName;
                        if (!isDirectory(dbDir))
                            continue;

                        std::vector<std::string> const sqlFiles = listEntries(dbDir, false, ".sql");
                        if (sqlFiles.empty())
                            continue;

                        if (!ensureTrackingTable(target))
                        {
                            WorldDatabase.HaltDelayThread();
                            CharacterDatabase.HaltDelayThread();
                            LoginDatabase.HaltDelayThread();
                            LogsDatabase.HaltDelayThread();
                            return false;
                        }

                        for (std::string const& fileName : sqlFiles)
                        {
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
                            std::vector<std::string> statements = splitSqlStatements(buffer.str());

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
