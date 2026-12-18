# Apple TV HD compiler trials

Use the same revision of the `atv` branch for each trial. Run the commands
from the repository with its existing private build setup. Wait for each run
to finish before dispatching the next one because the workflow shares a
concurrency group. The Build step logs the translated options, executable
bytes and Mach-O segment sizes. Record build time as well.

## Baseline and single-variable tests

```sh
gh workflow run tvos.yml --ref atv -f cpu=apple-a8 -f game_data=bundled -f pgo=off -f translated_o3=false -f translated_slp=false -f thin_lto=false
gh workflow run tvos.yml --ref atv -f cpu=apple-a8 -f game_data=bundled -f translated_o3=true
gh workflow run tvos.yml --ref atv -f cpu=apple-a8 -f game_data=bundled -f translated_slp=true
gh workflow run tvos.yml --ref atv -f cpu=apple-a8 -f game_data=bundled -f thin_lto=true
```

On a Mac, `bash Launcher/tvos/build-tvos.command --help` lists the local
equivalents. The defaults target the HD with `-mcpu=apple-a8`. Keep that
target throughout the build. A newer CPU or the runner's native instruction
set can cause illegal instructions on the HD.

* Translated functions use `-O2 -fno-fast-math -ffp-contract=off -fno-slp-vectorize`.
  Preserve guest rounding in all trials. Test `-O3` and SLP separately because
  unrolling, inlining and vector packing can grow the hot code or add shuffles.
  Runtime and registration code retain `-O3 -ffast-math` with existing
  per-source strict FP overrides. The quantized helper keeps its own
  `-O2 -fno-slp-vectorize` compile options.
* The base translator packs up to 72 address-ordered common shards by estimated
  compile cost and reuses saved boundaries. It requests 16 registration shards
  and emits a dispatch table. Keep the existing compile pool and shard count.
  ThinLTO can import small direct callees across shards and runtime files.
  Indirect calls may remain unresolved. Check link memory and time. The
  link-time SLP override uses an LLVM internal option when SLP is off, so
  verify acceptance with the selected Xcode. Full LTO would require processing
  the combined game IR at once.
* Retain frame pointers for the tvOS sampler and unwind information for
  exceptions and crash reports. ELF semantic interposition flags offer little
  rationale for this Mach-O executable. Mach-O already supports dead stripping
  by symbol and the dispatch table references game functions. Leave function
  sections and linker stripping unchanged.

## Profile-guided optimization

Try this first after the baseline. Use the same Xcode and clang versions for
recording and use. The instrumented build exists only to collect counts.

```sh
gh workflow run tvos.yml --ref atv -f cpu=apple-a8 -f game_data=bundled -f pgo=generate
```

Launch and keep the game foregrounded. By default it saves once after 300
seconds. Set the launch environment variable `MKW_PGO_WINDOW=45:180` to
discard the first 45 seconds and record the next 180. Allow for slower play
under instrumentation. Include 8-7 four-player, 1-1 and castle gameplay,
using separate launches if needed. Wait for `[pgo] wrote` and retrieve
`Library/Caches/WiiCompiled/Logs/pgo-<pid>.profraw` from the app container
before reinstalling. The counters are approximate across threads.

Copy the chosen recordings into a fresh local directory as `a8trial-01.profraw`,
`a8trial-02.profraw`, etc. Use a fresh prefix for each training set, including
in the dispatch filter. Only upload to the intended private repository.
Create the release once if absent.

```sh
gh release create pgo-data --target atv --title brim --notes brim --latest=false
gh release upload pgo-data a8trial-*.profraw
gh workflow run tvos.yml --ref atv -f cpu=apple-a8 -f game_data=bundled -f pgo=use -f 'pgo_profiles=a8trial-*.profraw'
```

Check the merged profile summary and the configure line for the profile path.
The workflow rejects fewer than 1,000 executed functions. This checks activity,
not whether a profile matches a changed binary. Retrain after translation or
substantial code changes.

Compare repeated warm runs at the same demo segment with identical settings,
without the sampler. Record median and slow-frame game time, GX, end_frame
and FPS. Check input, audio, physics, effects and transitions against baseline.
Keep the defaults until a result repeats on the HD without regressions.
