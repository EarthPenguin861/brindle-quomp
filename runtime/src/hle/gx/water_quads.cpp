// The water surface, d3d::rtexQuadManyTwin_c::drawTexQuadManyTwinNormal (0x8000B530): up to 1100 strips a
// wave, each its own GXBegin of one quad and 44 writes to the FIFO. In 1-4 that was 14% of the game thread.
// Here the function sets everything up with no quads to draw, and they follow as one list, byte for byte
// what it would have written. NSMBW_QUAD_RUNS=0 leaves it to the game.
#include "abi_bridge.h"
#include "det_clock.h"
#include "gx_internal.h"
#include "memory.h"
#include "water_quads.h"

extern "C" void func_8000B530(CpuContext* ctx);

extern "C" void WaterQuads_8000b530(CpuContext* ctx) {
    const uint32_t self = ctx->gpr[3];
    if (!HleQuadRuns() || DetClock::Enabled() || IsDisplayListActive() || !Memory::Contains(self, WaterQuads::kObjectBytes)) {
        func_8000B530(ctx);
        return;
    }
    const auto count = static_cast<int32_t>(Memory::Read32(self + WaterQuads::kCount));
    if (count <= 0 || count > WaterQuads::kMaxQuads) {
        func_8000B530(ctx);
        return;
    }
    Memory::Write32(self + WaterQuads::kCount, 0);
    func_8000B530(ctx);
    Memory::Write32(self + WaterQuads::kCount, static_cast<uint32_t>(count));

    static uint8_t vertices[WaterQuads::kMaxQuads * WaterQuads::kQuadBytes];
    WaterQuads::Write(Memory::GetPointer(self, WaterQuads::kObjectBytes), count, vertices);
    GXSetClipMode(GX_CLIP_DISABLE);  // on again at the end of the function, after its quads
    HleDrawVertices(GX_QUADS, GX_VTXFMT0, vertices, static_cast<uint32_t>(count) * WaterQuads::kQuadBytes,
                    static_cast<uint16_t>(count * 4));
    GXSetClipMode(GX_CLIP_ENABLE);
}

REGISTER_NATIVE_FUNCTION_AS(0x8000B530, WaterQuads_8000b530, "WaterQuads_8000b530");
