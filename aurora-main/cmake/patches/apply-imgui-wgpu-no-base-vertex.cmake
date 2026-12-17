# Source-level fix applied to the fetched Dear ImGui tree for tvOS builds.
#
# imgui_impl_wgpu merges every ImDrawList into one vertex buffer and draws each
# command with wgpuRenderPassEncoderDrawIndexed(..., baseVertex = global offset).
# Dawn's Metal backend turns a non-zero base vertex into
# -drawIndexedPrimitives:...baseVertex:baseInstance:, which needs Metal GPU
# family Apple3 (A9 and later). The Apple TV HD's A8 is Apple2: Metal raises an
# "APINotSupported" Objective-C exception as soon as ImGui draws a second window
# (a toast, the settings bar), which ends the process. Aurora's release builds
# enable Dawn's skip_validation, so Dawn's own DisableBaseVertex check never runs.
#
# The replacement binds the vertex buffer at the draw's byte offset instead and
# draws with base vertex 0, which every Metal GPU supports. sizeof(ImDrawVert)
# is 20, so the offset keeps WebGPU's 4-byte vertex-buffer alignment.
#
# The replacement is exact, checked and idempotent: an already-patched tree is
# left alone; a tree where the anchor is missing (a different ImGui revision)
# stops the configure instead of silently building without the fix.
#
# Used two ways:
#   - included by AuroraDearImguiProvider.cmake, which calls
#     aurora_imgui_apply_tvos_patches() on a pre-provided FETCHCONTENT_SOURCE_DIR_IMGUI;
#   - run as `cmake -DIMGUI_SOURCE_DIR=<dir> -P apply-imgui-wgpu-no-base-vertex.cmake`
#     from the FetchContent PATCH_COMMAND for a freshly extracted tarball.

function(aurora_imgui_apply_tvos_patches imgui_source_dir)
  set(_file "${imgui_source_dir}/backends/imgui_impl_wgpu.cpp")
  if (NOT EXISTS "${_file}")
    message(FATAL_ERROR "aurora: ImGui source tree at ${imgui_source_dir} has no backends/imgui_impl_wgpu.cpp")
  endif ()

  set(_old
[==[                wgpuRenderPassEncoderDrawIndexed(pass_encoder, pcmd->ElemCount, 1, pcmd->IdxOffset + global_idx_offset, pcmd->VtxOffset + global_vtx_offset, 0);
]==])
  set(_new
[==[                // aurora tvOS patch: no base-vertex draws (Metal GPU family Apple2, A8).
                // Bind the vertex buffer at this command's first vertex instead.
                const uint64_t aurora_vtx_byte_offset = (uint64_t)(pcmd->VtxOffset + global_vtx_offset) * sizeof(ImDrawVert);
                wgpuRenderPassEncoderSetVertexBuffer(pass_encoder, 0, fr->VertexBuffer, aurora_vtx_byte_offset, (uint64_t)fr->VertexBufferSize * sizeof(ImDrawVert) - aurora_vtx_byte_offset);
                wgpuRenderPassEncoderDrawIndexed(pass_encoder, pcmd->ElemCount, 1, pcmd->IdxOffset + global_idx_offset, 0, 0);
]==])

  file(READ "${_file}" _content)
  string(FIND "${_content}" "aurora tvOS patch: no base-vertex draws" _already)
  if (NOT _already EQUAL -1)
    return()
  endif ()
  string(FIND "${_content}" "${_old}" _anchor)
  if (_anchor EQUAL -1)
    message(FATAL_ERROR "aurora: ImGui tvOS patch 'no base-vertex draws' does not apply to ${_file}; "
      "the ImGui revision changed, review cmake/patches/apply-imgui-wgpu-no-base-vertex.cmake")
  endif ()
  string(REPLACE "${_old}" "${_new}" _content "${_content}")
  file(WRITE "${_file}" "${_content}")
  message(STATUS "aurora: ImGui tvOS patch applied: no base-vertex draws")
endfunction()

# Script mode (FetchContent PATCH_COMMAND).
if (CMAKE_SCRIPT_MODE_FILE AND DEFINED IMGUI_SOURCE_DIR)
  aurora_imgui_apply_tvos_patches("${IMGUI_SOURCE_DIR}")
endif ()
