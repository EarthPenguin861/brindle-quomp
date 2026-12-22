#include "frame_skip.h"

#include "platform/apple_target.h"
#include "runtime_config.h"

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cstdlib>

namespace FrameSkip {
namespace {

using Clock = std::chrono::steady_clock;

// The game starts each logic frame at a retrace, and sleeps until the next one even when that one has just
// gone by: a frame of 1.1 retraces costs two. So a frame that is late starts at once instead (LateForRetrace),
// which makes the lost time up over the next ones, and one drawn frame is left out when starting too late.
// Lateness is measured from when each frame should have started, and is gone once the game waits again.
constexpr int64_t kFrameNs = 1000000000 / 60;
constexpr int kMaxConsecutiveSkips = 1;  // smoother: the picture updates at least every 2nd logic frame
constexpr double kSkipLag = 0.5;         // frames late at its start: this one is not drawn
constexpr int64_t kMaxDebtNs = 2 * kFrameNs;
// The game's other threads (loading, sound) run while the main loop sleeps. After this many late starts in
// a row any lateness leaves a drawn frame out, which soon gets the loop to a sleep without losing time ...
constexpr int kLateStartsBeforeCatchUp = 4;
constexpr int kMaxLateStarts = 24;  // ... and in the end it sleeps regardless.
constexpr double kStaleLag = 12.0;       // the main loop was not waiting there (a load, a pause)

std::atomic<int> g_mode{-1};  // -1: not resolved yet

std::atomic<int64_t> g_nextNs{0};  // steady-clock ns at which the logic frame after this one should start; 0 = unset
std::atomic<int> g_lateStarts{0};  // in a row
std::atomic<bool> g_draw{true};
std::atomic<int> g_consecutiveSkips{0};

std::atomic<uint32_t> g_logic{0}, g_drawn{0}, g_skipped{0}, g_presented{0}, g_maxBehind{0};

#ifndef NSMBW_FRAME_SKIP_TEST_CLOCK
int64_t NowNs() {
    return std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now().time_since_epoch()).count();
}
#endif

Mode Resolve() {
    bool on = MKW_HOST_TVOS != 0;
    if (const auto configured = RuntimeConfigFile::FrameSkip()) {
        on = *configured;
    }
    if (const char* env = std::getenv("NSMBW_FRAME_SKIP"); env && *env) {
        on = env[0] != '0';
    }
    return on ? Mode::Auto : Mode::Off;
}

// How late the current logic frame started, in frames.
double LagFrames(int64_t nowNs) {
    const int64_t next = g_nextNs.load(std::memory_order_relaxed);
    if (next == 0) {
        return 0.0;
    }
    return std::max(0.0, static_cast<double>(nowNs - (next - kFrameNs)) / static_cast<double>(kFrameNs));
}

} // namespace

Mode GetMode() noexcept {
    int mode = g_mode.load(std::memory_order_relaxed);
    if (mode < 0) {
        mode = static_cast<int>(Resolve());
        g_mode.store(mode, std::memory_order_relaxed);
    }
    return static_cast<Mode>(mode);
}

void SetMode(Mode mode) noexcept {
    g_mode.store(static_cast<int>(mode), std::memory_order_relaxed);
    g_nextNs.store(0, std::memory_order_relaxed);  // set again by the next wait
    g_lateStarts.store(0, std::memory_order_relaxed);
    g_consecutiveSkips.store(0, std::memory_order_relaxed);
    g_draw.store(true, std::memory_order_relaxed);
    RuntimeConfigFile::SetFrameSkip(mode == Mode::Auto);
}

void BeginFrame() noexcept {
    g_logic.fetch_add(1, std::memory_order_relaxed);
    if (!Enabled()) {
        g_draw.store(true, std::memory_order_relaxed);
        g_drawn.fetch_add(1, std::memory_order_relaxed);
        return;
    }
    double lag = LagFrames(NowNs());
    if (lag > kStaleLag) {
        g_nextNs.store(0, std::memory_order_relaxed);
        lag = 0.0;
    }
    const uint32_t behind = lag > 0.0 ? static_cast<uint32_t>(lag) : 0u;
    uint32_t seen = g_maxBehind.load(std::memory_order_relaxed);
    while (behind > seen && !g_maxBehind.compare_exchange_weak(seen, behind, std::memory_order_relaxed)) {
    }
    int skips = g_consecutiveSkips.load(std::memory_order_relaxed);
    const double limit = g_lateStarts.load(std::memory_order_relaxed) >= kLateStartsBeforeCatchUp ? 0.0 : kSkipLag;
    const bool skip = lag > limit && skips < kMaxConsecutiveSkips;
    g_consecutiveSkips.store(skip ? skips + 1 : 0, std::memory_order_relaxed);
    g_draw.store(!skip, std::memory_order_relaxed);
    (skip ? g_skipped : g_drawn).fetch_add(1, std::memory_order_relaxed);
}

bool DrawThisFrame() noexcept {
    return g_draw.load(std::memory_order_relaxed);
}

void ForceDraw() noexcept {
    if (g_draw.exchange(true, std::memory_order_relaxed)) {
        return;
    }
    g_consecutiveSkips.store(0, std::memory_order_relaxed);
    g_skipped.fetch_sub(1, std::memory_order_relaxed);
    g_drawn.fetch_add(1, std::memory_order_relaxed);
}

bool LateForRetrace() noexcept {
    if (!Enabled()) {
        return false;
    }
    const int64_t next = g_nextNs.load(std::memory_order_relaxed);
    const int64_t now = NowNs();
    const int starts = g_lateStarts.load(std::memory_order_relaxed);
    if (next == 0 || now < next || static_cast<double>(now - next) > kStaleLag * kFrameNs || starts >= kMaxLateStarts) {
        return false;
    }
    g_lateStarts.store(starts + 1, std::memory_order_relaxed);
    // This frame's own start is due at `next`; what is owed beyond the limit is let go.
    g_nextNs.store(std::max(next + kFrameNs, now - kMaxDebtNs + kFrameNs), std::memory_order_relaxed);
    return true;
}

void WaitedForRetrace() noexcept {
    g_lateStarts.store(0, std::memory_order_relaxed);
    g_nextNs.store(NowNs() + kFrameNs, std::memory_order_relaxed);
}

bool Behind() noexcept {
    if (!Enabled()) {
        return false;
    }
    const double lag = LagFrames(NowNs());
    return g_lateStarts.load(std::memory_order_relaxed) > 0 || !g_draw.load(std::memory_order_relaxed) ||
           (lag >= 1.0 && lag <= kStaleLag);
}

bool SkippedThisFrame() noexcept {
    return Enabled() && !g_draw.load(std::memory_order_relaxed);
}

void NotePresented() noexcept {
    g_presented.fetch_add(1, std::memory_order_relaxed);
}

Stats TakeStats() noexcept {
    Stats s;
    s.logicFrames = g_logic.exchange(0, std::memory_order_relaxed);
    s.drawnFrames = g_drawn.exchange(0, std::memory_order_relaxed);
    s.skippedFrames = g_skipped.exchange(0, std::memory_order_relaxed);
    s.presentedFrames = g_presented.exchange(0, std::memory_order_relaxed);
    s.maxBehind = g_maxBehind.exchange(0, std::memory_order_relaxed);
    return s;
}

} // namespace FrameSkip
