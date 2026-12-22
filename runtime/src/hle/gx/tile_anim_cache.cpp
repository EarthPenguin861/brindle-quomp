// The animated tiles (coins, ? blocks, ...). Every frame the game draws the current picture of each one in
// a corner of the EFB and copies it into the course's tile atlas (dNitro::drawBg2_updateAnimePanel,
// 0x8010AD00: the atlas, the tile, the strip of pictures, which picture), although a picture stays up for
// several frames. The copy lands in the atlas's GPU texture, which keeps it, so a call that would put the
// same picture where it already is can be left out: on an Apple A8 each one costs about 0.7 ms of GPU time.
//
// A picture counts as in place only while the very textures it was copied into are still the ones holding
// that part of the atlas (AuroraPatchedTextureToken); a course or area change makes new ones. Each tile is
// also redrawn twice a second in any case. The coin tiles are redrawn every frame: their picture is the
// coin the game has just drawn (dCaptureCoin_c), always the same address with something new in it.
// NSMBW_TILE_ANIM=0 always runs the game's code, as lockstep play does.
#include "abi_bridge.h"
#include "det_clock.h"
#include "efb_slots.h"
#include "gx_internal.h"
#include "memory.h"

#include <dolphin/gx/GXAurora.h>

#include <array>
#include <cstdint>
#include <cstdlib>

extern "C" int g_gxFrameCount;
extern "C" void func_8010AD00(CpuContext* ctx);

namespace {
struct Panel {
    uint32_t atlas = 0, tile = 0, strip = 0, picture = 0;
    uint64_t token = 0;  // 0: not known to be in place
    int drawn = 0, seen = 0;
};
constexpr int kRedrawFrames = 32;  // drawn frames: 30 a second or so
constexpr int kGapFrames = 4;      // not asked for in this long: another scene

bool Enabled() {
    static const bool on = [] {
        const char* value = std::getenv("NSMBW_TILE_ANIM");
        return !DetClock::Enabled() && (value == nullptr || value[0] != '0');
    }();
    return on;
}

Panel& PanelFor(uint32_t atlas, uint32_t tile) {
    static std::array<Panel, 64> panels{};
    Panel* oldest = &panels[0];
    for (Panel& panel : panels) {
        if (panel.atlas == atlas && panel.tile == tile) {
            return panel;
        }
        if (panel.seen < oldest->seen) {
            oldest = &panel;
        }
    }
    *oldest = Panel{.atlas = atlas, .tile = tile};
    return *oldest;
}

// dBgTexMng_c::PanelAnimeObj_c::updateTexture (0x80087A40) gives these the captured coins.
bool IsCoinTile(uint32_t tile) { return tile == 30 || tile == 62 || tile == 47; }

void DrawPanel(CpuContext* ctx) {
    EfbSlots::BeginTile();
    func_8010AD00(ctx);
    EfbSlots::End();
}
}  // namespace

extern "C" void TileAnimePanel_8010ad00(CpuContext* ctx) {
    if (!Enabled() || IsCoinTile(ctx->gpr[4])) {
        DrawPanel(ctx);
        return;
    }
    const uint32_t atlas = ctx->gpr[3], tile = ctx->gpr[4], strip = ctx->gpr[5], picture = ctx->gpr[6];
    // Where the function copies to: 32x32 tiles of two bytes a pixel in an atlas 1024 wide.
    const uint32_t destination = atlas + (((tile & 0x1Fu) + ((tile << 3) & 0x1F00u)) << 8);
    const int frame = g_gxFrameCount;
    Panel& panel = PanelFor(atlas, tile);
    const bool same = panel.token != 0 && panel.strip == strip && panel.picture == picture &&
                      frame - panel.seen <= kGapFrames && frame - panel.drawn < kRedrawFrames + static_cast<int>(tile % 8);
    panel.seen = frame;
    const bool known = Memory::Contains(destination, 32);
    if (same && known && AuroraPatchedTextureToken(GuestToHostPtr(destination)) == panel.token) {
        return;
    }
    DrawPanel(ctx);
    panel.strip = strip;
    panel.picture = picture;
    panel.drawn = frame;
    panel.token = known ? AuroraPatchedTextureToken(GuestToHostPtr(destination)) : 0;
}

REGISTER_NATIVE_FUNCTION_AS(0x8010AD00, TileAnimePanel_8010ad00, "TileAnimePanel_8010ad00");
