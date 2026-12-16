// Natives that only NSMBW (SMNE01 rev 2) needs. They are written at NSMBW addresses: gen_map.py
// gives each address in this directory an identity row in nsmbw_map.inc, so the MKW-to-NSMBW
// translation in guest_region.h and the translator leaves them as they are.
#if defined(WIICOMP_GAME_NSMBW)

#include "hle_stubs.h"
#include "ppc_runtime.h"
#include "runtime_log.h"
#include <cstdint>

// fn_801D0CF0: reads the disc's BCA with DI command 0xDA (fn_801D2C20, IOS_IoctlAsync on /dev/di)
// and busy-waits for the callback, then compares 52 bytes of it with a copy in the game. The
// runtime has no DI device (MKW never sends 0xDA), so the callback never came and main() spun
// forever. There is no BCA here at all: report the check as passed, as the matching branch does.
extern "C" void NSMBW_DVDCheckBCA_801d0cf0() {
    RT_LOG(RT_TAG_RUNTIME) << "[nsmbw] disc BCA check skipped (no burst cutting area in this runtime)"
                           << std::endl;
}

PPC_NATIVE_OVERRIDE_VOID(801D0CF0, NSMBW_DVDCheckBCA_801d0cf0, (), ());

#endif
