#include "../../stack_trace.h"

#include <windows.h>

#include <dbghelp.h>

#include <cstdio>
#include <mutex>

#pragma comment(lib, "dbghelp.lib")

namespace caspar {

namespace {

// Not the pseudo handle of the process: CEF opens its own symbol session under that one.
HANDLE open_symbols()
{
    HANDLE session = nullptr;
    if (!DuplicateHandle(
            GetCurrentProcess(), GetCurrentProcess(), GetCurrentProcess(), &session, 0, FALSE, DUPLICATE_SAME_ACCESS))
        return nullptr;
    SymSetOptions(SymGetOptions() | SYMOPT_UNDNAME | SYMOPT_DEFERRED_LOADS | SYMOPT_LOAD_LINES);
    if (!SymInitialize(session, nullptr, TRUE)) {
        CloseHandle(session);
        return nullptr;
    }
    return session;
}

} // namespace

std::string to_string(const stack_trace& trace)
{
    static std::mutex           mutex; // dbghelp is for one thread at a time
    std::lock_guard<std::mutex> lock(mutex);
    static const HANDLE         session = open_symbols();

    if (session)
        SymRefreshModuleList(session); // modules that were loaded since the last text

    std::string result;
    char        text[64];
    int         n = 0;
    for (const auto& frame : trace.frames) {
        const auto address = reinterpret_cast<DWORD64>(frame.address());
        std::snprintf(text, sizeof(text), "%2d# ", n++);
        result += text;

        std::string module_name;
        HMODULE     module = nullptr;
        char        path[MAX_PATH];
        if (GetModuleHandleExA(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
                               static_cast<LPCSTR>(frame.address()),
                               &module) &&
            GetModuleFileNameA(module, path, MAX_PATH) > 0) {
            module_name = path;
            module_name = module_name.substr(module_name.find_last_of('\\') + 1);
            module_name = module_name.substr(0, module_name.find_last_of('.'));
        }

        alignas(SYMBOL_INFO) char buffer[sizeof(SYMBOL_INFO) + MAX_SYM_NAME] = {};

        auto symbol          = reinterpret_cast<SYMBOL_INFO*>(buffer);
        symbol->SizeOfStruct = sizeof(SYMBOL_INFO);
        symbol->MaxNameLen   = MAX_SYM_NAME;
        DWORD64 offset       = 0;
        if (session && SymFromAddr(session, address, &offset, symbol)) {
            result += symbol->Name;
        } else {
            // The offset too: the address alone says nothing once the process has ended.
            std::snprintf(text,
                          sizeof(text),
                          "0x%016llX (+0x%llX)",
                          address,
                          module ? address - reinterpret_cast<DWORD64>(module) : 0);
            result += text;
        }

        IMAGEHLP_LINE64 line   = {sizeof(IMAGEHLP_LINE64)};
        DWORD           column = 0;
        if (session && SymGetLineFromAddr64(session, address, &column, &line))
            result += " at " + std::string(line.FileName) + ":" + std::to_string(line.LineNumber);
        else if (!module_name.empty())
            result += " in " + module_name;
        result += "\n";
    }
    return result;
}

} // namespace caspar
