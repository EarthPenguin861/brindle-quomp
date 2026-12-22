#pragma once

// Animated tiles drawn side by side instead of over each other (efb_slots.cpp). Around one
// dNitro::drawBg2_updateAnimePanel, after its setup call.
namespace EfbSlots {
void BeginTile();
void End();
}  // namespace EfbSlots
