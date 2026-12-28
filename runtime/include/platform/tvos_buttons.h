#pragma once

#include "platform/siri_remote.h"

#include <array>

namespace SiriRemote {

// One decision per displayed frame, shared by the overlay and all KPAD reads.
// The game gets Menu on release so even a staggered chord cannot pause it.
class Buttons {
public:
    struct Frame {
        Sample game{};
        bool toggle = false;
        bool choose = false;
        bool exit = false;
    };

    template<class PauseQuery>
    Frame Update(const Sample& raw, bool settings, bool blocked, uint64_t now, PauseQuery paused,
                 bool softwarePlay = false) {
        Frame out;
        out.game.remote = raw.remote;
        const bool released = !raw.click && !raw.playPause && !raw.menu && !raw.touching;
        if (waitForRelease) {
            waitForRelease = !released;
            return out;
        }
        // The key events can straddle frames in either order. Keep short
        // taps for release if they end during the chord interval.
        if (raw.menu || settings || blocked) playDown = false;
        if (raw.menu && raw.playPause) {
            out.toggle = true;
            waitForRelease = true;
            menuDown = false;
            return out;
        }
        if (settings || blocked) {
            out.choose = settings && raw.click && !raw.menu && !raw.playPause;
            waitForRelease = raw.click || (!settings && !released);
            menuDown = false;
            return out;
        }
        if (raw.menu) {
            if (!menuDown) beganPaused = paused();
            menuDown = true;
            return out;
        }
        out.game = raw;
        if (raw.playPause && !playDown) {
            // In pause, Play means Back and can wait until release. In a
            // level, allow sustained running after the initial chord check.
            playIsBack = paused();
            playReady = now + (softwarePlay ? 100 : 30);
        }
        if (raw.playPause) {
            out.game.playPause = !playIsBack && now >= playReady;
        } else if (playDown && !playSent) {
            out.game.playPause = true;
        }
        playDown = raw.playPause;
        playSent = out.game.playPause;
        // A held first press can never become an exit as the pause window opens.
        out.exit = menuDown && beganPaused && paused();
        out.game.menu = menuDown && !out.exit;
        menuDown = false;
        return out;
    }

private:
    bool waitForRelease = false;
    bool menuDown = false;
    bool beganPaused = false;
    bool playDown = false;
    bool playSent = false;
    bool playIsBack = false;
    uint64_t playReady = 0;
};

// A controller's Menu (+) and View (-) buttons, which together open the settings. Each is held back for a
// moment, in case the other one follows; a shorter tap is still delivered, once let go.
class PadChord {
public:
    struct Out {
        bool plus = false, minus = false;
    };

    Out Update(bool start, bool back, uint64_t now) {
        if (m_chord) {
            m_chord = start || back;
            return {};
        }
        if (start && back) {
            m_chord = true;
            m_start = m_back = {};
            return {};
        }
        return {Hold(m_start, start, now), Hold(m_back, back, now)};
    }
    void Reset() { *this = {}; }

private:
    static constexpr uint64_t kWaitMs = 80, kTapMs = 50;
    struct Key {
        bool down = false;
        uint64_t since = 0, tapUntil = 0;
    };
    static bool Hold(Key& key, bool down, uint64_t now) {
        if (down) {
            if (!key.down) key = {true, now, 0};
            return now - key.since >= kWaitMs;
        }
        if (key.down) {
            key.down = false;
            if (now - key.since < kWaitMs) key.tapUntil = now + kTapMs;
        }
        return now < key.tapUntil;
    }
    Key m_start, m_back;
    bool m_chord = false;
};

// What the settings menu reads from one controller. Sticks as SDL gives them: -1 up .. 1 down.
struct MenuPad {
    bool up = false, down = false, a = false;
    float leftY = 0.0f, rightY = 0.0f;
};

// Row movement and A in the settings menu, one decision per displayed frame, open or not, so that what
// is already held as it opens does nothing. Every source is watched for itself: one that stays pushed
// (a thumb resting on the remote, a drifting stick) cannot shut out the others.
class MenuNav {
public:
    static constexpr int kPads = 4;
    struct Out {
        int step = 0;  // -1 the row above, 1 the row below
        bool click = false;
    };

    // `remote`: the Siri Remote's or keys' direction, 1 up, -1 down. A click there keeps it from moving.
    Out Update(int remote, bool remoteClick, const std::array<MenuPad, kPads>& pads) {
        Out out;
        const auto move = [&](int source, int direction, bool ignore) {
            if (direction != 0 && direction != m_held[source] && !ignore && out.step == 0) out.step = -direction;
            m_held[source] = direction;
        };
        move(0, remote, remoteClick);
        for (int i = 0; i < kPads; ++i) {
            const MenuPad& pad = pads[i];
            const int source = 1 + i * 3;
            move(source, int(pad.up) - int(pad.down), false);
            move(source + 1, Stick(pad.leftY, m_held[source + 1]), false);
            move(source + 2, Stick(pad.rightY, m_held[source + 2]), false);
            out.click |= pad.a && !m_a[i];
            m_a[i] = pad.a;
        }
        return out;
    }
    // One bit for each source that points somewhere, for the log.
    unsigned Held() const {
        unsigned mask = 0;
        for (int i = 0; i < kSources; ++i) mask |= unsigned(m_held[i] != 0) << i;
        return mask;
    }

private:
    static constexpr int kSources = 1 + kPads * 3;
    // A stick moves past 0.6 and has to come back under 0.4, so it does not stutter at the edge.
    static int Stick(float y, int held) {
        const float up = held > 0 ? 0.4f : 0.6f, down = held < 0 ? 0.4f : 0.6f;
        return y < -up ? 1 : y > down ? -1 : 0;
    }
    std::array<int, kSources> m_held{};
    std::array<bool, kPads> m_a{};
};

// Menu + View on any controller: true once when both are down, then not again until both are let go.
class ChordToggle {
public:
    bool Update(bool both, bool either) {
        const bool toggle = both && !m_held;
        m_held = both || (m_held && either);
        return toggle;
    }

private:
    bool m_held = false;
};

} // namespace SiriRemote
