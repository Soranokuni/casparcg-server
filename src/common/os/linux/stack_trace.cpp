#include "../../stack_trace.h"

namespace caspar {

std::string to_string(const stack_trace& trace) { return boost::stacktrace::to_string(trace.frames); }

} // namespace caspar
