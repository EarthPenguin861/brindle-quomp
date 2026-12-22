// The spinning coins (dCaptureCoin_c::drawOpa, 0x8008AC60) and the animated tiles
// (dNitro::drawBg2_updateAnimePanel, 0x8010AD00) are each drawn in a 32x32 square below the picture and
// copied into a texture, one after the other: every coin at (0, 488), every tile at (0, 456). On an Apple
// GPU a copy that the next drawing overwrites ends the render pass, about 0.7 ms each, and a desert level
// has eight a frame. Drawn side by side instead, in the otherwise unused row at 488, they are all copied
// after one pass (aurora's join_render_passes), next to the light textures the game itself lays out so in
// the row at 456.
//
// A tile covers its square completely without blending, so what was there cannot matter; a coin's square
// is cleared by its own copy, as (0, 488) was. NSMBW_EFB_SLOTS=0 draws them where the game does.
#include "abi_bridge.h"
#include "det_clock.h"
#include "efb_slots.h"
#include "gx_internal.h"

#include <cstdlib>

extern "C" int g_gxFrameCount;
extern "C" void func_8008AC60(CpuContext* ctx);

EfbSlot g_efbSlot;

namespace {
constexpr int kEfbSlotSize = 32, kEfbSlots = 640 / kEfbSlotSize, kEfbCoinSlots = 2, kEfbLines = 528;

bool EfbSlotsEnabled() {
    static const bool on = [] {
        const char* value = std::getenv("NSMBW_EFB_SLOTS");
        return !DetClock::Enabled() && (value == nullptr || value[0] != '0');
    }();
    return on;
}

// The next of the slots [first, first + count) this frame; they come round again when all are used.
int NextEfbSlot(int (&state)[2], int first, int count) {
    if (state[0] != g_gxFrameCount) {
        state[0] = g_gxFrameCount;
        state[1] = 0;
    }
    return first + state[1]++ % count;
}
}  // namespace

void EfbSlots::BeginTile() {
    // drawBg2_setupAnimePanel has just made this the viewport: 32x32 below the picture.
    const int from = static_cast<int>(g_viewportState[1]);
    const int row = from + kEfbSlotSize;
    if (!EfbSlotsEnabled() || g_viewportState[0] != 0.f || g_viewportState[2] != 32.f || g_viewportState[3] != 32.f ||
        row + kEfbSlotSize > kEfbLines) {
        return;
    }
    static int s_tiles[2] = {-1, 0};
    g_efbSlot = {true, from, NextEfbSlot(s_tiles, kEfbCoinSlots, kEfbSlots - kEfbCoinSlots) * kEfbSlotSize, row};
    GXSetViewport(static_cast<float>(g_efbSlot.left), static_cast<float>(row), 32.f, 32.f, g_viewportState[4],
                  g_viewportState[5]);
    GXSetScissor(static_cast<uint32_t>(g_efbSlot.left), static_cast<uint32_t>(row), 32, 32);
}

void EfbSlots::End() { g_efbSlot.active = false; }

extern "C" void CaptureCoinDrawOpa_8008ac60(CpuContext* ctx) {
    static int s_coins[2] = {-1, 0};
    const int slot = EfbSlotsEnabled() ? NextEfbSlot(s_coins, 0, kEfbCoinSlots) : 0;
    if (slot != 0) {
        g_efbSlot = {true, 488, slot * kEfbSlotSize, 488};
    }
    func_8008AC60(ctx);
    EfbSlots::End();
}

REGISTER_NATIVE_FUNCTION_AS(0x8008AC60, CaptureCoinDrawOpa_8008ac60, "CaptureCoinDrawOpa_8008ac60");
