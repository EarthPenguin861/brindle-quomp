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
    };

    Frame Update(const Sample& raw, bool settings, bool blocked) {
        Frame out;
        out.game.remote = raw.remote;
        const bool released = !raw.click && !raw.playPause && !raw.menu && !raw.touching;
        if (waitForRelease) {
            waitForRelease = !released;
            return out;
        }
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
            menuDown = true;
            return out;
        }
        out.game = raw;
        out.game.menu = menuDown;
        menuDown = false;
        return out;
    }

private:
    bool waitForRelease = false;
    bool menuDown = false;
};

} // namespace SiriRemote
