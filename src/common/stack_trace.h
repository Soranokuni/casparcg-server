#pragma once

#ifndef NOMINMAX
#define NOMINMAX
#endif
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#include <boost/stacktrace.hpp>

#include <ostream>
#include <string>

namespace caspar {

// PlayOut fork: a stack trace with its own text. On Windows Boost attaches a debugger to the process for each text
// it makes and never lets go: every logged exception left one handle per thread of the process behind.
struct stack_trace
{
    boost::stacktrace::stacktrace frames;
};

std::string to_string(const stack_trace& trace);

inline std::ostream& operator<<(std::ostream& stream, const stack_trace& trace) { return stream << to_string(trace); }

} // namespace caspar
