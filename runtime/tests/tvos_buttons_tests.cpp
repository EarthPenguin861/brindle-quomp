// Standalone: c++ -std=c++20 -Iruntime/include runtime/tests/tvos_buttons_tests.cpp
#include "platform/tvos_buttons.h"
#include <cassert>
#include <initializer_list>

int main() {
    for (unsigned chan = 0; chan < 4; ++chan) {
        assert(SiriRemote::PadPort(chan, false) == static_cast<int>(chan));
        assert(SiriRemote::PadPort(chan, true) == static_cast<int>(chan) - 1);
    }
    SiriRemote::Buttons buttons;
    SiriRemote::Sample r;
    r.remote = true;
    bool paused = false;
    uint64_t now = 0;
    auto poll = [&](bool settings = false) {
        now += 16;
        return buttons.Update(r, settings, settings, now, [&] { return paused; });
    };
    auto neutral = [](const auto& f) {
        assert(!f.exit && f.game.remote && !f.game.menu && !f.game.playPause && !f.game.click && !f.game.touching);
    };
    r.menu = true;
    for (int i = 0; i < 10; ++i) neutral(poll());
    r.playPause = true;
    assert(poll().toggle);
    assert(!poll(true).toggle);
    r.playPause = false;
    neutral(poll(true));
    r.menu = false;
    neutral(poll(true));
    // Resume: the same click and touch can remain held after the overlay closes.
    r.click = r.touching = true;
    assert(poll(true).choose);
    neutral(poll());
    r.click = false;
    neutral(poll());
    r.touching = false;
    neutral(poll());
    r.click = true;
    assert(poll().game.click);
    r.click = false;
    // Closing by chord, with either button released first.
    for (bool menuFirst : {true, false}) {
        r.menu = r.playPause = true;
        assert(poll(true).toggle);
        r.menu = !menuFirst;
        r.playPause = menuFirst;
        neutral(poll());
        r.menu = r.playPause = false;
        neutral(poll());
    }
    r.menu = true;
    neutral(poll());
    r.menu = false;
    assert(poll().game.menu);
    neutral(poll());
    r.playPause = true;
    neutral(poll());
    neutral(poll());
    r.menu = true;
    const auto reversed = poll();
    assert(reversed.toggle);
    neutral(reversed);
    r.menu = r.playPause = false;
    neutral(poll());
    // A one-frame tap survives. Held Play still produces a continuous run.
    r.playPause = true;
    neutral(poll());
    r.playPause = false;
    assert(poll().game.playPause);
    neutral(poll());
    r.playPause = true;
    neutral(poll());
    neutral(poll());
    assert(poll().game.playPause);
    assert(poll().game.playPause);
    r.playPause = false;
    neutral(poll());
    r.menu = true;
    neutral(poll());
    paused = true;
    neutral(poll());
    r.menu = false;
    assert(!poll().exit);
    r.playPause = true;
    for (int i = 0; i < 20; ++i) neutral(poll());
    r.menu = true;
    auto chord = poll();
    assert(chord.toggle && !chord.exit);
    r.menu = r.playPause = false;
    neutral(poll(true));
    r.menu = true;
    neutral(poll());
    r.menu = false;
    const auto quit = poll();
    assert(quit.exit && !quit.game.menu);
    neutral(poll());
    paused = false;
    r.playPause = true;
    for (int i = 0; i <= 96; i += 16) {
        neutral(buttons.Update(r, false, false, now + i, [&] { return paused; }, true));
    }
    r.menu = true;
    assert(buttons.Update(r, false, false, now + 98, [&] { return paused; }, true).toggle);

    // A controller's Menu + View.
    SiriRemote::PadChord pad;
    uint64_t at = 1000;
    auto step = [&](bool start, bool back, int ms) {
        int plus = 0, minus = 0;
        for (int i = 0; i < ms; i += 16, at += 16) {
            const auto o = pad.Update(start, back, at);
            plus += o.plus;
            minus += o.minus;
        }
        return plus * 100 + minus;
    };
    assert(step(true, false, 48) == 0);    // Menu first, then View: neither reaches the game
    assert(step(true, true, 300) == 0);
    assert(step(false, true, 300) == 0);   // let go one by one
    assert(step(false, false, 300) == 0);
    assert(step(true, false, 32) == 0);    // a short tap arrives after it, once
    const int tap = step(false, false, 300);
    assert(tap >= 200 && tap <= 400 && tap % 100 == 0);
    assert(step(false, true, 400) >= 18);  // held on its own
    assert(step(false, false, 300) == 0);

    // The settings menu: opened by Menu + View in either order, let go one by one, then moved.
    using SiriRemote::MenuPad;
    for (bool startFirst : {true, false}) {
        for (bool releaseStartFirst : {true, false}) {
            SiriRemote::ChordToggle toggle;
            SiriRemote::MenuNav nav;
            std::array<MenuPad, SiriRemote::MenuNav::kPads> pads{};
            const auto feed = [&](bool start, bool back) { return toggle.Update(start && back, start || back); };
            const auto idle = [&] { assert(nav.Update(0, false, pads).step == 0); };
            assert(!feed(startFirst, !startFirst));                  // the first button alone
            idle();
            assert(feed(true, true));                                // both down: once
            for (int i = 0; i < 20; ++i) assert(!feed(true, true));
            assert(!feed(!releaseStartFirst, releaseStartFirst));    // one let go
            assert(!feed(true, true));                               // and pressed again: nothing
            assert(!feed(!releaseStartFirst, releaseStartFirst));
            assert(!feed(false, false));
            // D-pad and both sticks, each press one row, no repeat while held.
            auto& p = pads[0];
            const auto press = [&](auto set, int step) {
                set();
                assert(nav.Update(0, false, pads).step == step);
                idle();
                p = {};
                idle();
            };
            press([&] { p.up = true; }, -1);
            press([&] { p.down = true; }, 1);
            press([&] { p.leftY = -1.0f; }, -1);
            press([&] { p.leftY = 1.0f; }, 1);
            press([&] { p.rightY = -1.0f; }, -1);
            press([&] { p.rightY = 1.0f; }, 1);
            press([&] { p.rightY = 0.5f; }, 0);  // not far enough
            assert(!feed(!startFirst, startFirst));
            assert(feed(true, true));   // and the chord closes it again
        }
    }
    {
        SiriRemote::MenuNav nav;
        std::array<MenuPad, SiriRemote::MenuNav::kPads> pads{};
        // Something held for good (the remote's touch surface, another controller's stick) does not
        // stop the first controller.
        for (int i = 0; i < 2; ++i) nav.Update(1, false, pads);
        pads[0].down = true;
        assert(nav.Update(1, false, pads).step == 1);
        pads[0].down = false;
        pads[1].leftY = -1.0f;
        for (int i = 0; i < 2; ++i) nav.Update(0, false, pads);
        pads[0].down = true;
        assert(nav.Update(0, false, pads).step == 1);
        pads = {};
        nav.Update(0, false, pads);
        // A stick at rest against its own drift still leaves the D-pad working.
        pads[0].leftY = 0.8f;
        nav.Update(0, false, pads);
        pads[0].up = true;
        assert(nav.Update(0, false, pads).step == -1);
        pads = {};
        nav.Update(0, false, pads);
        // Trembling at the edge is one press.
        int steps = 0;
        for (float y : {0.65f, 0.55f, 0.65f, 0.55f, 0.65f}) {
            pads[0].leftY = y;
            steps += nav.Update(0, false, pads).step;
        }
        assert(steps == 1);
        // A click on the remote does not move the row under it.
        pads = {};
        nav.Update(0, false, pads);
        assert(nav.Update(-1, true, pads).step == 0);
        assert(nav.Update(-1, false, pads).step == 0);
        // A held as the menu opens selects nothing; pressed afresh it selects once.
        pads[0].a = true;
        assert(nav.Update(0, false, pads).click);
        assert(!nav.Update(0, false, pads).click);
        pads[0].a = false;
        nav.Update(0, false, pads);
        pads[0].a = true;
        assert(nav.Update(0, false, pads).click);
    }
}
