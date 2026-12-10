#ifndef H_SHARED_MUTEX
#define H_SHARED_MUTEX

#include <shared_mutex>

namespace nonstd
{
// The same type whatever the language standard: modules built as C++17
// (TortoiseBots) share classes holding it (Config) with the C++14 core.
#if defined(_MSC_FULL_VER) && _MSC_FULL_VER >= 190023918 && !defined(_USING_V110_SDK71_)
    using shared_mutex = std::shared_mutex;
#else
    using shared_mutex = std::shared_timed_mutex;
#endif
}

#endif