#pragma once

#include "common.hpp"

#include <dolphin/gx/GXEnum.h>

namespace aurora::gfx::tex_copy_conv {

enum class SampleFilter : uint8_t {
  Nearest,
  Linear,
};

struct ConvRequest {
  GXTexFmt fmt;
  wgpu::TextureView srcView; // View of resolved EFB / offscreen color/depth
  Range uniformRange;        // UV transform uniform (offset + scale)
  TextureHandle dst;         // Destination texture
  SampleFilter sampleFilter = SampleFilter::Nearest;
  bool forceOpaqueAlpha = false;
};

bool needs_conversion(GXTexFmt fmt);

void initialize();
void shutdown();
void run(const wgpu::CommandEncoder& cmd, const ConvRequest& req);
void blit(const wgpu::CommandEncoder& cmd, const ConvRequest& req);

// Small copies on the Apple TV: a render pass costs the tile-based GPU about the same however small its
// target is, and NSMBW makes some 26 of them a frame. As compute they all share one pass.
// NSMBW_COPY_COMPUTE=0 draws them as before.
struct BatchedCopy {
  ConvRequest req;
  bool convert = false;  // run(), or else blit()
};
// Whether a copy target of this size should be created with StorageBinding, for run_batch.
bool batch_size(uint32_t width, uint32_t height, wgpu::TextureFormat format) noexcept;
bool can_batch(const ConvRequest& req, bool convert) noexcept;
// In order, each seeing what the ones before it wrote.
void run_batch(const wgpu::CommandEncoder& cmd, const std::vector<BatchedCopy>& copies);

} // namespace aurora::gfx::tex_copy_conv
