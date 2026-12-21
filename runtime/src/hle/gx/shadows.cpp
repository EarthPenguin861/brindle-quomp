// Shadows off (Video settings; [video] disabled_post_processing_paths bit 0x100): the shadows characters
// and objects cast on the scenery behind them. The game draws every caster's silhouette into a texture
// (dMakeShadowTex_c::drawOpa, 0x8008B2F0) and lays that over the background (dDrawShadowProjMap_c::drawOpa,
// 0x8008B510). Both are reached only through their vtables. Off, both still run on the guest exactly as
// they do on, but aurora skips their primitives, and the copy of a silhouette texture nobody then reads
// (AuroraSetDrawDrop), so guest memory is the same either way.
#include "abi_bridge.h"
#include "game_graphics_options.h"

#include <dolphin/gx/GXAurora.h>

extern "C" void func_8008B2F0(CpuContext* ctx);
extern "C" void func_8008B510(CpuContext* ctx);

namespace {
constexpr uint32_t kShadowsOffBit = 0x100u;

template <void (*Draw)(CpuContext*)>
void DrawUnlessOff(CpuContext* ctx) {
    if ((RuntimeGameGraphicsOptions::DisabledPostProcessingPaths() & kShadowsOffBit) == 0) {
        Draw(ctx);
        return;
    }
    AuroraSetDrawDrop(true);
    Draw(ctx);
    AuroraSetDrawDrop(false);
}
}  // namespace

extern "C" void MakeShadowTexDrawOpa_8008b2f0(CpuContext* ctx) { DrawUnlessOff<func_8008B2F0>(ctx); }
extern "C" void DrawShadowProjMapDrawOpa_8008b510(CpuContext* ctx) { DrawUnlessOff<func_8008B510>(ctx); }

REGISTER_NATIVE_FUNCTION_AS(0x8008B2F0, MakeShadowTexDrawOpa_8008b2f0, "MakeShadowTexDrawOpa_8008b2f0");
REGISTER_NATIVE_FUNCTION_AS(0x8008B510, DrawShadowProjMapDrawOpa_8008b510, "DrawShadowProjMapDrawOpa_8008b510");
