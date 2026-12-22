#pragma once

#include <cstdint>
#include <cstring>

// The vertices of d3d::rtexQuadManyTwin_c::drawTexQuadManyTwinNormal, from the object's memory (big-endian).
namespace WaterQuads {
constexpr int kMaxQuads = 1100;
constexpr uint32_t kQuadBytes = 4 * 24;  // position (3 floats), color, two s16 texture coordinates
// Four rows of kMaxQuads points, one per corner, then two colors, the count and the two texture scrolls.
constexpr uint32_t kRow[4] = {72, 13272, 26472, 39672};
constexpr uint32_t kColorTop = 52872;
constexpr uint32_t kColorBottom = 52876;
constexpr uint32_t kCount = 52880;
constexpr uint32_t kScroll0 = 52888;
constexpr uint32_t kScroll1 = 52890;
constexpr uint32_t kObjectBytes = 52892;

inline void Write(const uint8_t* object, int count, uint8_t* out) {
    const auto be16 = [object](uint32_t at) { return static_cast<uint32_t>(object[at] << 8 | object[at + 1]); };
    const uint32_t scroll0 = be16(kScroll0), scroll1 = be16(kScroll1);
    const auto put16 = [&out](uint32_t value) {
        *out++ = static_cast<uint8_t>(value >> 8);
        *out++ = static_cast<uint8_t>(value);
    };
    for (int i = 0; i < count; ++i) {
        const uint32_t left = static_cast<uint32_t>(i % 11) * 93u;
        for (int corner = 0; corner < 4; ++corner) {
            const uint32_t s = corner == 1 || corner == 2 ? left + 92u : left;
            const uint32_t t = corner < 2 ? 0u : 1023u;
            std::memcpy(out, object + kRow[corner] + 12u * static_cast<uint32_t>(i), 12);
            std::memcpy(out + 12, object + (corner < 2 ? kColorTop : kColorBottom), 4);
            out += 16;
            put16(scroll0 + s);
            put16(t);
            put16(scroll1 + s);
            put16(t);
        }
    }
}
}  // namespace WaterQuads
