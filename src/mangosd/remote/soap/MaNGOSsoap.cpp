#include "MaNGOSsoap.h"
#include "stdsoap2.h"

#include <atomic>
#include <chrono>
#include <cstdint>
#include <memory>
#include <thread>

#include "World.h"
#include "Log.h"
#include "AccountMgr.h"

#include "IO/Networking/IpAddress.h"
#include "IO/Multithreading/CreateThread.h"

class SOAPCommand
{
 public:
    static void OnPrint(void* opaquePointer, char const* msg);
    static void OnCommandFinished(void* opaquePointer, bool success);

    std::string m_printBuffer;
    bool m_success = false;
    std::atomic<bool> m_finished{false};
};

// CliCommandHolder passes its callback argument through void* and may outlive
// the SOAP request during shutdown, so the callback owns its own shared_ptr to
// the command state. OnCommandFinished releases that wrapper; if the world
// discards a queued command without calling back, the process is shutting down.
void SOAPCommand::OnPrint(void* opaquePointer, char const* msg)
{
    auto* holder = static_cast<std::shared_ptr<SOAPCommand>*>(opaquePointer);
    if (!holder || !*holder || !msg)
        return;

    (*holder)->m_printBuffer += msg;
}

void SOAPCommand::OnCommandFinished(void* opaquePointer, bool success)
{
    auto* holder = static_cast<std::shared_ptr<SOAPCommand>*>(opaquePointer);
    if (!holder)
        return;

    std::shared_ptr<SOAPCommand> state = *holder;
    delete holder;

    if (state)
    {
        state->m_success = success;
        state->m_finished.store(true, std::memory_order_release);
    }
}

namespace
{
    int const MaxRequestBytes = 64 * 1024;
    int const CommandTimeoutSeconds = 30;

    int (*s_defaultParse)(struct soap*) = nullptr;

    // 0 on success with the account id stored in soap->user; else the HTTP
    // status to answer with.
    int Authenticate(struct soap* soap)
    {
        soap->user = nullptr;

        if (!soap->userid || !soap->passwd)
            return 401;

        uint32 const accountId = sAccountMgr.GetId(soap->userid);
        if (!accountId)
            return 401;

        if (!sAccountMgr.CheckPassword(accountId, soap->passwd))
            return 401;

        if (sAccountMgr.IsAccountBannedInDatabase(accountId))
        {
            sLog.Out(LOG_BASIC, LOG_LVL_BASIC, "MaNGOSsoap: banned account '%s' from %s refused", soap->userid, soap->host);
            return 403;
        }

        // The rank cache is filled at startup and by .account set gmlevel; an account
        // inserted or promoted by SQL while the world runs is not in it. Read the row.
        if (sAccountMgr.GetSecurityFromDatabase(accountId) < SEC_ADMINISTRATOR)
            return 403;

        soap->user = reinterpret_cast<void*>(static_cast<std::uintptr_t>(accountId));
        return SOAP_OK;
    }

    int ParseAndAuthenticate(struct soap* soap)
    {
        int const error = s_defaultParse(soap);
        if (error)
            return error;                                       // gsoap's own verdict (405 for GET, SOAP_STOP, ...)

        if (World::IsStopped())
            return soap->error = 503;                           // shutting down: no database work, no command

        soap->authrealm = "MaNGOS";                             // http_parse clears it per request; read when a 401 is built

        int status = Authenticate(soap);

        // A declared length over the cap is refused as 413 here; recv_maxlength
        // cuts off a caller that lies about it or sends chunked (that one gets a
        // closed connection, not a status).
        if (status == SOAP_OK && soap->length > MaxRequestBytes)
            status = 413;

        // An HTTP status returned from fparse on a POST travels soap_begin_recv ->
        // soap_begin_serve -> soap_send_fault: the same fault-with-status response
        // the handler's own 401/403 produce, and the socket is closed with the
        // body unread.
        return soap->error = status;
    }
}

void SoapThreadBody(struct soap* soap)
{
    while (!World::IsStopped())
    {
        if (!soap_valid_socket(soap_accept(soap)))
            continue; // most likely, we ran into an accept timeout

        auto ip = IO::Networking::IpAddress::FromIpv4Uint32(soap->ip);
        sLog.Out(LOG_RA, LOG_LVL_BASIC, "MaNGOSsoap: Accepted connection from %s", ip.ToString().c_str());

        soap_serve(soap); // handle soap request
    }

    sLog.Out(LOG_RA, LOG_LVL_MINIMAL, "MaNGOSsoap: Stopping...");
    soap_end(soap);
    soap_done(soap);
    soap_destroy(soap);
}

std::unique_ptr<std::thread> StartSoapThread(std::string const& bindHost, uint16 bindPort)
{
    struct soap* soap = soap_new();
    soap_init(soap);
    soap_set_imode(soap, SOAP_C_UTFSTRING);
    soap_set_omode(soap, SOAP_C_UTFSTRING);

    soap->accept_timeout = 3; // sec | Check every 3 seconds if World::IsStopped()
    soap->recv_timeout = 5; // sec
    soap->send_timeout = 5; // sec
    soap->transfer_timeout = 5; // sec | whole message; recv/send timeouts are per call
    soap->recv_maxlength = MaxRequestBytes; // 0 would let a caller stream any size into memory

    // gsoap's default HTTP parser reads the headers (Basic auth included) and
    // returns before the body; authenticate there, so an anonymous, banned or
    // under-ranked caller is refused before a single byte of the envelope is read.
    s_defaultParse = soap->fparse;
    soap->fparse = &ParseAndAuthenticate;

    int const acceptBacklogCount = 50;

    if (!soap_valid_socket(soap_bind(soap, bindHost.c_str(), bindPort, acceptBacklogCount)))
    {
        sLog.Out(LOG_RA, LOG_LVL_ERROR, "MaNGOSsoap: Couldn't bind to %s:%d", bindHost.c_str(), bindPort);
        soap_done(soap);
        soap_destroy(soap);
        return nullptr;
    }

    sLog.Out(LOG_BASIC, LOG_LVL_MINIMAL, "MaNGOSsoap: Bound to http://%s:%d/", bindHost.c_str(), bindPort);

    return IO::Multithreading::CreateThreadPtr("SOAP", [soap]()
    { SoapThreadBody(soap); });
}

/// Defined by soap.stub
int ns1__executeCommand(soap* soap, char* command, char** result)
{
    // Authenticated in ParseAndAuthenticate before the body was read; a request
    // that reaches here without an id did not pass through it.
    uint32 const accountId = static_cast<uint32>(reinterpret_cast<std::uintptr_t>(soap->user));
    if (!accountId)
        return 401;

    if (!command || !*command)
        return soap_sender_fault(soap, "Parameter 'command' can not be empty", "The supplied command was an empty string");

    sLog.Out(LOG_BASIC, LOG_LVL_DEBUG, "MaNGOSsoap: Received command '%s'", command);

    // Commands run on the world thread. The holder and callbacks share ownership
    // of this state so a timeout or shutdown return cannot leave a dangling pointer.
    std::shared_ptr<SOAPCommand> commandHolder = std::make_shared<SOAPCommand>();
    std::shared_ptr<SOAPCommand>* callbackArg = new std::shared_ptr<SOAPCommand>(commandHolder);
    sWorld.QueueCliCommand(new CliCommandHolder(accountId, SEC_CONSOLE, callbackArg, command, &SOAPCommand::OnPrint, &SOAPCommand::OnCommandFinished));

    auto const deadline = std::chrono::steady_clock::now() + std::chrono::seconds(CommandTimeoutSeconds);
    while (!commandHolder->m_finished.load(std::memory_order_acquire))
    {
        if (World::IsStopped())
            return soap_receiver_fault(soap, "Server is shutting down", "The command may not have been executed");

        if (std::chrono::steady_clock::now() >= deadline)
            return soap_receiver_fault(soap, "Command timed out", "The command may still be running or was not executed");

        std::this_thread::sleep_for(std::chrono::milliseconds(50));
    }

    char* printBuffer = soap_strdup(soap, commandHolder->m_printBuffer.c_str());
    if (!commandHolder->m_success)
        return soap_sender_fault(soap, printBuffer, printBuffer);

    *result = printBuffer;
    return SOAP_OK;
}

/// Namespace definition for gSOAP.
/// We must define this, because gSOAP is using it as an external symbol
struct Namespace namespaces[] =
    {{ "SOAP-ENV", "http://schemas.xmlsoap.org/soap/envelope/" }, // must be first
     { "SOAP-ENC", "http://schemas.xmlsoap.org/soap/encoding/" }, // must be second
     { "xsi", "http://www.w3.org/1999/XMLSchema-instance", "http://www.w3.org/*/XMLSchema-instance" },
     { "xsd", "http://www.w3.org/1999/XMLSchema", "http://www.w3.org/*/XMLSchema" },
     { "ns1", "urn:MaNGOS" },     // "ns1" namespace prefix
     { nullptr, nullptr }
    };
