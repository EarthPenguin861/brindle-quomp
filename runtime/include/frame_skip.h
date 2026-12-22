#pragma once

#include <cstdint>

// Game speed independent of render speed (NSMBW). The game's logic runs at 60 frames per real second;
// when the device cannot also draw every frame, some frames skip their draw pass.
//
// Guest side (task 22): call FrameSkip::BeginFrame() once at the top of each game logic frame (before
// the frame's calc/draw split), then wrap the per-frame draw pass in `if (FrameSkip::DrawThisFrame())`.
// DrawThisFrame() is cheap, thread-safe, and stable for the whole frame (decided in BeginFrame).
// Always true when the mode is Off, so the game behaves as before.
//
// Host side (task 21): decides from when each frame should have started how late it is, lets a late one
// start without waiting for another retrace, and skips encoding/present on skipped frames.
namespace FrameSkip {

enum class Mode : int { Off = 0, Auto = 1 };

// Current mode. Default Auto on tvOS and Off elsewhere; overridden by Config.toml [video] frame_skip
// (true/false) and by the environment variable NSMBW_FRAME_SKIP=0/1 (read once; env wins).
Mode GetMode() noexcept;
// Changes the mode at run time (settings overlay) and persists it to Config.toml.
void SetMode(Mode mode) noexcept;
inline bool Enabled() noexcept { return GetMode() == Mode::Auto; }

// Starts a logic frame: advances the logic-frame counter and decides whether this frame draws.
void BeginFrame() noexcept;
// True when this frame's draw pass should run. Always true while Off, or before the first BeginFrame().
bool DrawThisFrame() noexcept;
// Guest: the game could not skip this frame after all (HOME Menu, reset, disc error, its own cap) and
// drew it. Makes it a drawn frame so the host presents the picture instead of dropping it.
void ForceDraw() noexcept;

// The main loop is about to sleep until the next retrace (EGG::AsyncDisplay::beginFrame). True when this
// frame should have started already: it then starts at once. WaitedForRetrace() after a sleep it did take.
bool LateForRetrace() noexcept;
void WaitedForRetrace() noexcept;
// Host: this frame started late, or the one before was not drawn (Auto only). VIWaitForRetrace returns at once.
bool Behind() noexcept;
// Host: the frame being finished was a skipped one (its GPU submit and present are dropped).
bool SkippedThisFrame() noexcept;
// Host: a picture was actually presented.
void NotePresented() noexcept;

// Counters since the last call, for the [vi] fps log line.
struct Stats {
    uint32_t logicFrames = 0;
    uint32_t drawnFrames = 0;
    uint32_t skippedFrames = 0;
    uint32_t presentedFrames = 0;
    uint32_t maxBehind = 0; // worst lag in frames inside the window
};
Stats TakeStats() noexcept;

} // namespace FrameSkip
