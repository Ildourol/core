#ifndef MANGOSSOAP_H
#define MANGOSSOAP_H

#include <memory>
#include <string>
#include <thread>
#include "Platform/Define.h"

// SOAP remote-command interface. Off unless SOAP.Enabled = 1. HTTP Basic auth
// carries the GM account; it is checked before the request body is read
// (401 wrong credentials, 403 banned or below administrator rank). A declared
// Content-Length over 64 KiB is refused with 413; an undeclared or chunked
// body over that is cut off and the connection closed. Command waits are
// bounded and fail cleanly when the world stops.
std::unique_ptr<std::thread> StartSoapThread(std::string const& bindHost, uint16 bindPort);

#endif
