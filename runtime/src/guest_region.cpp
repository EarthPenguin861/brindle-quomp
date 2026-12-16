#include <unordered_set>
#include <mutex>
#include "guest_abi/guest_region.h"

#include <cstdio>
#include <cstdlib>

namespace GuestRegion {

void FatalUnknownAddress(uint32_t pal) noexcept {
    std::fprintf(stderr, "Guest region: PAL address 0x%08X has no %s address in guest_versions.inc\n",
                 pal, CurrentFacts().gameId);
    std::fflush(stderr);
    std::abort();
}

#if defined(WIICOMP_GAME_NSMBW)
void NoteUnmappedAddress(uint32_t pal) noexcept {
    static thread_local uint32_t last = 0;
    if (pal == last) {
        return;
    }
    last = pal;
    static std::mutex mutex;
    static std::unordered_set<uint32_t> reported;
    std::lock_guard<std::mutex> lock(mutex);
    if (reported.insert(pal).second) {
        std::fprintf(stderr, "[nsmbw] MKW address 0x%08X has no NSMBW counterpart; using scratch\n", pal);
    }
}
#endif

} // namespace GuestRegion
