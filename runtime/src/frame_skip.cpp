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

constexpr double kFrameUs = 1000000.0 / 60.0;
constexpr int kMaxConsecutiveSkips = 1;  // smoother: the picture updates at least every 2nd logic frame
constexpr double kSkipThresholdFrames = 1.0;
constexpr double kRebaseBehindFrames = 12.0;  // a hitch (load, pause) is not caught up on
constexpr double kRebaseAheadFrames = 2.0;

std::atomic<int> g_mode{-1};  // -1: not resolved yet

std::atomic<int64_t> g_baseNs{0};  // steady-clock ns of logic frame 0; 0 = unset
std::atomic<uint64_t> g_frames{0}; // logic frames since the base
std::atomic<bool> g_draw{true};
std::atomic<int> g_consecutiveSkips{0};

std::atomic<uint32_t> g_logic{0}, g_drawn{0}, g_skipped{0}, g_presented{0}, g_maxBehind{0};

int64_t NowNs() {
    return std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now().time_since_epoch()).count();
}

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

// Frames the logic is behind the 60 Hz clock (negative: ahead).
double LagFrames(int64_t nowNs) {
    const int64_t base = g_baseNs.load(std::memory_order_relaxed);
    if (base == 0) {
        return 0.0;
    }
    const double elapsedUs = static_cast<double>(nowNs - base) / 1000.0;
    return elapsedUs / kFrameUs - static_cast<double>(g_frames.load(std::memory_order_relaxed));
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
    g_baseNs.store(0, std::memory_order_relaxed);  // restart the clock on the next frame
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
    const int64_t now = NowNs();
    if (g_baseNs.load(std::memory_order_relaxed) == 0) {
        g_baseNs.store(now, std::memory_order_relaxed);
        g_frames.store(0, std::memory_order_relaxed);
    }
    double lag = LagFrames(now);
    if (lag > kRebaseBehindFrames || lag < -kRebaseAheadFrames) {
        // Far behind (a load, a pause) or far ahead (the game idled): restart the clock here.
        g_baseNs.store(now, std::memory_order_relaxed);
        g_frames.store(0, std::memory_order_relaxed);
        lag = 0.0;
    }
    g_frames.fetch_add(1, std::memory_order_relaxed);
    const uint32_t behind = lag > 0.0 ? static_cast<uint32_t>(lag) : 0u;
    uint32_t seen = g_maxBehind.load(std::memory_order_relaxed);
    while (behind > seen && !g_maxBehind.compare_exchange_weak(seen, behind, std::memory_order_relaxed)) {
    }
    int skips = g_consecutiveSkips.load(std::memory_order_relaxed);
    const bool skip = lag >= kSkipThresholdFrames && skips < kMaxConsecutiveSkips;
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

bool Behind() noexcept {
    return Enabled() && LagFrames(NowNs()) >= kSkipThresholdFrames;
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
