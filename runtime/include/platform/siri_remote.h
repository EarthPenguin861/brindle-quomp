#pragma once

#include <cstdint>
namespace SiriRemote {

// One poll of the remote and the controllers around it (src/platform/tvos/siri_remote_tvos.mm).
struct Sample {
    bool remote = false;               // a Siri Remote with motion sensors is connected
    bool gameController = false;       // a full game controller is connected too
    float gravity[3] = {};             // remote frame: x right, y toward the touch surface end,
                                       // z out of the face; g units
    float userAcceleration[3] = {};    // acceleration without gravity, g units
    bool hasRotationRate = false;      // the remote reports its gyroscope
    float rotationRate[3] = {};        // radians per second about the axes above
    bool click = false;                // touch surface pressed
    bool playPause = false;
    bool menu = false;
    bool touching = false;             // a finger rests on the touch surface
    float touchX = 0.0f;               // finger position, -1 (left) .. 1 (right), remote upright
    float touchY = 0.0f;               // -1 (bottom) .. 1 (top)
};
void Poll(Sample& sample) noexcept;

// Keep SDL ports stable for their mappings, motion and button combinations.
// The motion remote occupies Wii channel zero only while connected.
constexpr int PadPort(uint32_t channel, bool remoteConnected) noexcept {
    return static_cast<int>(channel) - (remoteConnected ? 1 : 0);
}
}
