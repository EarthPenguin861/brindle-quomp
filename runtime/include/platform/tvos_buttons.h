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

} // namespace SiriRemote
