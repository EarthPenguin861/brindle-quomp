#pragma once

#include "platform/siri_remote.h"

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

} // namespace SiriRemote
