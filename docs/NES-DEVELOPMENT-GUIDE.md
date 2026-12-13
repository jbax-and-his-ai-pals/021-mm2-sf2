# NES ROM Hacking & Development Guidebook

A practical, battle-tested field guide to NES ROM hacking, 6502 performance engineering, mapper migrations, PPU/IRQ mastery, and automated verification. Every pattern, pitfall, and workflow here was forged across 1,240+ builds, 11 NES games, and multiple mappers during the development of *Zelda II: Barba Edition* and its crossover subgames.

---

## Table of Contents

1. [Foundation & Clean-Room Build Architecture](#1-foundation--clean-room-build-architecture)
2. [Disassembly, Memory Archaeology & Free-Space Discipline](#2-disassembly-memory-archaeology--free-space-discipline)
3. [Mapper Migrations & Multi-Mapper Architecture](#3-mapper-migrations--multi-mapper-architecture)
4. [PPU, CHR, OAM & Scanline IRQ Mastery](#4-ppu-chr-oam--scanline-irq-mastery)
5. [6502 Performance, NMI Cycle Budgets & Zero-Lag Engineering](#5-6502-performance-nmi-cycle-budgets--zero-lag-engineering)
6. [Audio, DPCM & Classic 6502/NES Pitfalls](#6-audio-dpcm--classic-6502nes-pitfalls)
7. [Automated Testing, Watchdogs & Verification Strategy](#7-automated-testing-watchdogs--verification-strategy)
8. [Human Playtesting, Checkpoints & Visual Review Workflows](#8-human-playtesting-checkpoints--visual-review-workflows)
9. [AI-Assisted & Multi-Session ROM Hacking Workflow](#9-ai-assisted--multi-session-rom-hacking-workflow)

---

## 1. Foundation & Clean-Room Build Architecture

### Clean Source ROM Discipline
- **Never modify or commit original ROMs.** Store user-supplied base ROMs in a gitignored `roms/` directory and open them read-only.
- **Verify exact SHA-256 / CRC32 on every build.** Fail immediately if the input dump does not match the expected revision (e.g., USA PRG0 vs. PRG1).

### Guarded Overlay Patching vs. Reassembling Upstream Disassemblies
- **Do not blindly trust upstream disassemblies to rebuild byte-for-byte.** Even well-known community disassemblies often differ from the target ROM by hundreds of bytes (omitted bank-end mapper stubs, shifted references, or missing CHR chunks). Use disassemblies as a **read-only research reference**, not your build input.
- **Use guarded overlays (`overlay.put`) for every ROM write.** Every patch site should declare:
  1. The target bank/offset.
  2. The **exact expected original bytes** at that location.
  3. An overlap check that rejects any two writes touching the same byte.
- This catches off-by-one addresses, wrong ROM revisions, and accidental hook collisions at build time before an emulator ever boots.

### Recipe-Only Asset Pipelines
- **Never commit original game pixels, audio, or disassembled code.** Keep only authored assets (e.g., JSON sprite/palette definitions) and **extraction/conversion recipes** (Python scripts that read tiles/tables from the verified base ROM at build time and merge or transform them).
- Keep generated previews (`.png`, `.wav`) in a gitignored `build/` directory.

### Reproducible Builds, Monotonic Numbering & Build Reports
- **Emit a structured `build-report.json` on every build** containing:
  - Source and output SHA-256 hashes.
  - Monotonic build number (stored in a local SQLite history like `.build-history.sqlite3` so it survives cleaning `build/`, while identical rebuilds reuse the same number).
  - Full symbol table and every changed byte range.
- **Benefits:** Emulator test runners can read exact symbol addresses and dynamic lengths (such as trimmed DPCM sample sizes) from `build-report.json` instead of hardcoding brittle addresses in test scripts.

### Patch Distribution Hygiene (BPS)
- **Single-source BPS limitation:** BPS patches diff against a single source ROM. If your hack embeds data from a second commercial ROM (e.g., a multi-game crossover), the combined `.bps` will contain literal bytes from that guest ROM.
- **Keep combined multi-ROM `.bps` patches local** and ship only single-game `.bps` patches publicly.
- **Automate a third-party-literal audit** in your release packager: scan every public `.bps` for long byte runs matching other base ROMs and fail the release build if any appear.
- **Verify cryptographic parity:** Every release build should apply each `.bps` to its clean base ROM in memory and assert that the resulting SHA-256 matches the playable `.nes` byte for byte.

---

## 2. Disassembly, Memory Archaeology & Free-Space Discipline

### Indexing the Disassembly
- Grepping a 100 KB+ disassembly repeatedly wastes time and context. Maintain a compact **bank index** (`$ADDR -> label -> StartLine–EndLine`) so you can jump straight to the exact slice you need.

### Proving Padding Is Actually Free
Never assume a run of `$FF` or `$00` bytes is free space without proving it:
1. **Check control flow before it:** Does the preceding instruction terminate (`JMP`, `RTS`, `RTI`, or an unconditional branch)?
2. **Grep for all references:** Confirm no `JSR`, `JMP`, `LDA`, or pointer table references any address in the span.
3. **Watch out for false `$FF` runs:**
   - **High-byte operands of live instructions:** E.g., `JMP $FF49` at `$FF49` has `$FF` at `$FF4B`. Overwriting `$FF4B` corrupts the jump target.
   - **Data tables:** Enemy damage tables, palette tables, or level headers frequently contain `$FF` as a sentinel or damage code.

### Reclaiming Space In Place
When a bank is full, you can often **pay for new hooks inside existing vanilla code** without claiming new padding:
- Remove dead vanilla instructions (e.g., a `LDA / BEQ / LDY` whose results are immediately overwritten).
- Replace verbose 16-bit math or redundant `ADC`/`SBC` sequences with tighter equivalents.
- Share common `RTS`/`RTI` tails (`NativeReturn0`) across nearby routines.
- Whenever you compact or shift a routine's tail, **re-scan all branches in that routine** to ensure no branch lands in the newly freed bytes.

### Fixed-Bank Survival
In mappers with a fixed bank (e.g., `$C000-$FFFF` in MMC1, `$E000-$FFFF` in MMC3), fixed-bank space is your scarcest resource:
- **Keep the fixed bank tiny:** Only put NMI/IRQ vectors, bank-switch gateways, and hot per-frame fast paths there. Move all feature logic to switchable banks.
- **Build a `FarCall` gateway ABI:** Save/restore `A/X/Y/P` and scratch `$00/$01` around bank switches.
- **Read-only ROM bank identity bytes:** To support **nested** far calls without maintaining a fragile software bank shadow, find an offset in `$8000-$BFFF` where every PRG bank already has a distinct byte (verified at build time). Push the caller's identity byte onto the stack before switching, and restore it on return.
- **Keep hot fast-paths in the fixed bank:** If a hook fires inside an inner loop (e.g., per-enemy or per-projectile), check the early-out condition (like `EXTRA_LIVE == 0`) in the fixed bank *before* paying for a bank switch.

### RAM, WRAM, OAM & CHR Allocation Discipline
- **Maintain a single living `MEMORY-MAP.md`** documenting every claimed byte of Zero Page, RAM, WRAM (`$6000-$7FFF`), OAM, and CHR.
- **Freeze telemetry blocks early:** If you plan to support RetroAchievements or external trackers, reserve a fixed WRAM block (e.g., `$6800-$683F`) with a magic header and version byte, and keep it untouched across builds.
- **Reuse WRAM safely across mutually exclusive modes:** Overworld-only buffers (like foliage animation) can be safely aliased by side-view-only buffers (like town sign state), provided both systems re-initialize cleanly on mode transitions.
- **Never touch vanilla save/collision/room regions** in `$6000-$7FFF` without full disassembly verification.

---

## 3. Mapper Migrations & Multi-Mapper Architecture

### Why Migrate Early
Don't fight a restrictive mapper (NROM, CNROM, MMC1, AxROM) if your hack needs scanline splits, fine CHR animation, extra PRG, or banked WRAM. **Migrating to MMC3 (Mapper 4) early** unlocks:
- Hardware scanline IRQs (eliminating fragile Sprite-0 busy-wait loops).
- 1 KB / 2 KB CHR banking (enabling per-frame liquid/grass/flame animations and scene-specific sprite banks).
- 8 KB PRG banking and 8 KB+ WRAM.

### MMC1 → MMC3 Migration Checklist
1. **Replace serial shift-register writes** (`STA $E000` × 5) with MMC3 `$8000` (bank select) / `$8001` (bank data) writes.
2. **Shadow `$8000` in WRAM** (e.g., `$64D5`): If an NMI or lag frame interrupts a bank-select sequence, the NMI must restore `$8000` before returning, or the interrupted code will write `$8001` to the wrong register.
3. **Remove obsolete Sprite-0 busy-wait loops:** Vanilla MMC1 games often burn ~1,700+ cycles/frame polling `$2002` for a Sprite-0 hit. Replacing them with MMC3 scanline IRQs immediately recovers huge CPU headroom.
4. **Configure A12 scanline IRQs** (`$C000` latch, `$C001` reload, `$E000` disable/ack, `$E001` enable).

### Migrating Other Mappers to MMC3
- **NROM / CNROM:** Straightforward; map PRG into `$8000-$FFFF` and convert 8 KB CHR banks to MMC3 2 KB/1 KB slots.
- **AxROM (32 KB PRG switching, CHR-RAM):** Relocate the small per-bank `$E000-$FFFF` reset/NMI tails from banks 1–3 into a single shared fixed bank + WRAM, then switch `$8000-$BFFF` normally.
- **MMC2 (`$FD/$FE` auto-latching):** Replace automatic tile-triggered CHR latches with timed MMC3 scanline IRQs, and audit every screen/cutscene/intermission for split alignment.
- **The 32 KB CHR-RAM Gotcha:** NES 2.0 Mapper 4 with 32 KB banked CHR-RAM works in modern emulators (like Mesen) but **fails on older flashcarts and emulators that clamp MMC3 CHR-RAM to 8 KB**. For universal standalone MMC3 compatibility, drop to standard **8 KB CHR-RAM (iNES 1.0)** or migrate to **CHR-ROM**.

### Two-Tier Mapper Strategy
If you want both maximum-ambition features *and* broad hardware/flashcart compatibility:
- **Flagship Tier (e.g., NES 2.0 Mapper 176 / FK23C):** Supports 512 KB+ PRG/CHR, 32 KB banked WRAM, hybrid CHR-ROM/RAM, and alternate fixed-bank mirrors (useful for multi-game carts or extra DPCM sample sets).
- **Compatibility Tier (Mapper 4 / MMC3):** Universal support for older flashcarts, broad emulators, and RetroAchievements. Keep both builds functionally identical wherever hardware permits, documenting the few unavoidable tradeoffs (e.g., compact DPCM laughs or curated CHR-ROM lineups instead of a dynamic CHR-RAM mixer).

### Multi-Game / Portal Architecture
When embedding guest NES games inside a host game:
1. **Isolate each guest in its own WRAM bank** (`$A1` / `$5FF0-$5FF2`).
2. **Save host state** (`$0000-$07FF`, PPU nametables, and palettes) into a dedicated WRAM bank before launching the guest.
3. **Seed guest RNG across reset** (e.g., write host RNG bytes to `$7FF0-$7FF7` after the guest's RAM clear).
4. **Mute APU & IRQs cleanly** on every transition (`$4015=0`, `$4011=0`, `$E000=0`, `$4017=$40`) to prevent stuck notes or stray IRQs.
5. **Use a 4-stage intake pipeline** for new guest ROMs:
   - *Stage 1 (Triage):* Classify by mapper and CHR-ROM vs. CHR-RAM.
   - *Stage 2 (Minimal Adapter):* Virtualize mapper writes, add `PORTAL_BOOT`, `Start+Select` return hook (with ~60-frame debounce), and one `PORTAL_WIN_HOOK`.
   - *Stage 3 (Rapid-Test Gate):* Automate door-entry, `Start+Select`, and win-return tests in Mesen.
   - *Stage 4 (Greenlight & Polish):* Upgrade art, audio, and transitions.

---

## 4. PPU, CHR, OAM & Scanline IRQ Mastery

### Respect the VBlank Budget (~2,273 Cycles)
- **Never let `$2006/$2007` writes spill past scanline 260** into pre-render scanline `-1` (`261`) or visible scanlines. Doing so corrupts nametables/attributes and causes visible screen flashes.
- **Spread heavy PPU transfers across quiet NMIs:** For example, when capturing live PPU attributes before opening a pause menu, read **1 row per NMI** on the quiet frames before drawing the menu, rather than reading all rows in one VBlank.
- **Defer optional palette/CHR updates** whenever a pause menu or VBlank PPU macro is already running.

### MMC3 Scanline IRQs & A12 Pitfalls
- **8×16 sprites & spurious A12 clocks:** MMC3's scanline counter clocks on PPU `A12` rising edges. If an `8×16` sprite fetches from the wrong pattern table (such as vanilla blank `$F5` tiles), it triggers extra `A12` edges and skews your IRQ split lines. **Solution:** Copy OAM to a shadow page (`$6500`), rebase `8×16` tiles to the active pattern tables, and hide blank `$F5` cells (`Y = $F8`).
- **Enable interrupts (`CLI`) early:** If you use an early-frame split (e.g., scanline 6), execute `CLI` *before* running a heavy sound driver in VBlank, or the IRQ will fire late and tear the top rows.
- **Guard lag frames and NMI exit:**
  - Use `BIT $2002` guards and a lock-free `IRQ_GEN` counter so `NmiEndRestore` knows whether an IRQ already ran.
  - **Never re-enable NMI while a non-home PRG bank is mapped.**
- **Mid-scanline split timing:** For `$2006/$2005/$2005/$2006` scroll splits, preload `t` and land the final `$2006` write squarely inside HBlank (dots 254–317, after the dot-256 Y increment and before dot-321 tile fetch), accounting for `BIT/BVC` poll jitter and 4-cycle DMC fetches.
- **Simplicity rule:** If a mid-HUD scrolling marquee requires multiple fragile scanline splits, replace it with a **VBlank-rewritten fixed status-bar ticker** (1 letter every N frames). It eliminates split tearing and letter clipping entirely.

### Preventing CHR Tile Collisions ("Fix One Tile, Stomp Another")
- **Isolate scene-specific art into dedicated CHR banks** (e.g., town-only R3/R4 banks) instead of overwriting shared side-view banks where another room's enemy or item lives.
- **Dynamic on-demand CHR swaps:** If a spell or effect needs temporary tiles, swap them in via a one-shot VBlank request, and **always restore the vanilla bank on Pause and mode transitions**.
- **Guard critical tiles at build time:** Assert in `build.py` and unit tests that HUD meter pairs (`$6E/$70`), item tiles (`$8A-$9B`), and villager sprites remain vanilla in all shared banks.

### OAM & the 8-Sprites-Per-Scanline Limit
- **Use an OAM DMA shadow page (`$6500`):** Let vanilla code write to `$0200`, then compose, rebase, reorder, and extend sprites into `$6500` before DMAing `$6500` to OAM.
- **Rotate OAM priority on odd/even frames (`$12 & 1`):** Alternating whether the player's outer columns or enemies appear earlier in OAM turns permanent sprite dropout into tolerable 30 Hz flicker.
- **Promote critical sprites:** Place player faces, combo banners, and targeting reticles in the lowest free OAM slots so background clouds or particles never clip them.
- **Never borrow HUD meter OAM slots** (e.g., `$F8/$FC`), and prefer **8×16 sprite glyphs** over nametable writes for dynamic floating text in scrolling rooms.

### Shared Palette Hazards
- **Audit palette sharing before recoloring:** If boss HP bars, player HUD bars, and fireballs share Sprite Palette 1 (`$3F15`), recoloring a boss on Palette 1 will break your HUD and projectiles. Move the boss to an unused sprite palette (e.g., Palette 3 `$3F1D`) instead.

---

## 5. 6502 Performance, NMI Cycle Budgets & Zero-Lag Engineering

### The NTSC Frame Budget
- An NTSC frame has **~29,780 CPU cycles**. Aim for **<27,000 cycles** on peak frames to leave safe headroom for RNG bursts and sound drivers.

### Measure First, Optimize Second
Use Mesen's cycle profiler and automated stress harnesses (`perf_stress.py`, `busy_rooms.py`) to find real bottlenecks. In practice, the biggest lag culprits are rarely raw collision math—they are:
1. **Repeated bank switches inside inner loops** (e.g., calling a `FarCall` for every enemy when a feature isn't even active).
2. **Un-cached room scans** running every frame instead of once on room load.
3. **Leftover Sprite-0 busy-wait loops** burning ~1,700 cycles/frame.
4. **Redundant OAM clears/copies.**

### High-Impact 6502 Optimizations
- **Fixed-bank fast-path early exits:** Check `ACTIVE_FLAG == 0` in the fixed bank before switching banks.
- **Active-feature bitmasks:** Skip entire subsystems in 1–2 instructions when no timed effect is running.
- **Hoist per-frame math out of per-enemy loops:** Compute shared targets (like a decoy's X coordinate) once before the enemy loop instead of once per enemy.
- **Unroll hot loops:** Unrolling OAM clears, OAM shadow copies (8×), and tile remaps saves hundreds of cycles per frame.
- **Cache room-level properties on load:** Scan for clouds, chimneys, or liquid once on room entry.
- **Use lookup tables** instead of runtime multiplication/division (e.g., boss HP bar step tables).
- **Smart load governors:** Throttle secondary effects (like extra queued projectiles) when enemy/projectile counts are high—**but test edge cases**: over-tightening a governor by a single `INY` can starve boss fights.

### What Didn't Help
- **Alternate-frame collision thinning** yielded no measurable cycle win and hurt gameplay feel. Optimize bank switches and loops instead.

---

## 6. Audio, DPCM & Classic 6502/NES Pitfalls

### DPCM (`$4010–$4015`) Best Practices
- **Hardware constraints:** Sample addresses must be **64-byte aligned** (`$C000 + 64*A`), and lengths must be **`16*L + 1` bytes**. Encode audio as LSB-first 1-bit delta streams.
- **Alternate fixed-bank mirrors:** On mappers that support it (like FK23C), place alternate sample sets (e.g., octave-up Game Over laughs) in an alternate fixed-bank mirror with identical executable code.
- **Prevent startup DAC pops:** Ease `$4011` from `$00` to `$40` with a short two-step DAC ramp before the first sample plays.
- **Duck pulse channels during voice:** Use a 256-byte lookup table to halve pulse volume nibbles (-6 dB) while preserving duty/envelope bits so voice samples cut through music cleanly.

### The DMC Controller Glitch & DMA Jitter
- **Controller glitch:** When DMC is active (`$4015 & $10 != 0`), DMA fetches can corrupt `$4016` serial reads. **Always double-read `$4016` until two consecutive reads match**, and use a fast single-read path when `$4015 & $10 == 0`.
- **DMA jitter:** Each DMC fetch steals ~4 CPU cycles, which will shift cycle-timed Sprite-0 splits. Design HBlank windows wide enough to absorb worst-case DMC fetches.

### Classic 6502 & Game-Hacking Footguns
- **Flag clobbering:** `LDX #$F4` before `BEQ` overwrites the Zero flag! Always preserve or re-test flags before branching.
- **Restoring temporary collision origins:** If a custom check (like fireball-vs-block) temporarily overwrites the player's attack origin (`$047E/$0480`), restore it immediately afterward or melee/downstab hitboxes will vanish.
- **Visual height vs. physical hitbox:** When drawing a taller sprite (e.g., 24×48), keep physical hitboxes anchored to the native body coordinates, not the taller art top.
- **Interrupts around WRAM bank switches:** Always wrap `$A001` / WRAM bank switches in `SEI` / `CLI` if an NMI or IRQ could fire mid-switch.

---

## 7. Automated Testing, Watchdogs & Verification Strategy

### The Layered Verification Pyramid
1. **Unit tests (`unittest`):** Fast (<1 min) checks for tooling, CHR/OAM reservation invariants, and catalog/text consistency.
2. **Build guards (`build.py`):** Always-on checks for expected original bytes, non-overlapping patches, protected HUD/item tiles, and `chr_census.check_rom`.
3. **Targeted Mesen Lua scenarios:** Fast (5–35 s) headless scripts testing specific mechanics (combat, bosses, doors, audio, IRQ splits).
4. **Full suite (`run_suite.py`):** Runs all scenarios sequentially and grades fresh reports.
5. **Passive watchdogs (running inside every scenario):**
   - **HUD/CHR Watchdog:** Fails if HUD meter tiles, sprites, or pixels differ from vanilla, or if an unguarded CHR bank is mapped.
   - **Vanilla Sprite Census:** Snapshots OAM ownership and compares every sprite drawn by unchanged vanilla code against its original source bank—catching "fix one tile, stomp another" bugs automatically.
6. **Perf & stress matrices (`perf_stress.py`, `busy_rooms.py`):** Automated autopilot runs measuring NMI avg/peak cycles, lag frames, and HUD shifts across dozens of rooms.
7. **Checkpoint tour (`pack_tour.py`):** Plays every F-key checkpoint for a few seconds with watchdogs enabled to catch bugs in rooms no scripted scenario reaches.
8. **Human playtest:** Final check for feel, look, and sound.

### Milestone Checklists
- **Every edit (2–5 min):** Build + unit tests + 1–3 targeted Lua scenarios.
- **Feature done (25–40 min):** Rebuild `play/` + unit tests + full suite + regenerate affected checkpoint set + human playtest.
- **Release candidate (1.5–3 h):** Numbered release build + compat rebuilds + full suites on both mappers + all packs + checkpoint tour + scanline/graphics sweeps + BPS packaging & literal audit + hash freeze.

### Headless Mesen Lua Best Practices
- **Run scenarios sequentially:** Never run multiple headless Mesen instances concurrently in the same checkout if they share `build/` output paths.
- **Never hardcode volatile literals:** Read symbol addresses and sample lengths from `build-report.json` or generated `.inc` files.
- **Filter execution hooks by PRG bank**, not just CPU address—otherwise another bank's code at `$B743` will trigger false callbacks.
- **Trigger states naturally:** Don't teleport `PC` mid-NMI to force Game Over; instead, set the game's frame timer low and let it expire naturally.
- **Lua syntax gotcha:** Never emit a literal newline inside single-quoted `'...'` strings in Lua; use `\n` or `string.char(10)`.
- **Prove watchdogs on planted bugs:** Before trusting a green watchdog, plant a replica of the bug it's meant to catch and verify it fails.

---

## 8. Human Playtesting, Checkpoints & Visual Review Workflows

### Deterministic F1–F10 Checkpoint Packs
- **Generate save-state packs keyed by ROM SHA-256** (`build/test-pack/<hash>/<set>/`) using Lua state-builder scripts.
- **Isolate test profiles** from normal play saves, and restore F1–F10 slots from master `.mss` files on launch so testers can press an F-key repeatedly to retry.
- **Validate every generated state** by reloading it in headless Mesen and checking invariants.
- **Avoid stale state bugs:** Recompute derived stats (like next-level XP targets) from ROM tables, and clear overlapping enemies when placing the player.

### Visual Review & `play/` Hygiene
- **Batch comparison sheets (`comparison.png`):** When tuning pixel art (portraits, sprites), render candidate ROMs in Mesen and stitch cropped captures side-by-side for fast producer sign-off.
- **Keep `play/` always fresh:** Every build should update `play/` with the latest ROMs, `.bps` patches, and `.cmd` launchers, and remove any stale `-b<N>.nes` files that could shadow the fresh build.

---

## 9. AI-Assisted & Multi-Session ROM Hacking Workflow

### The Frozen-Prefix Rule (Prompt-Cache Stability)
- Keep your top-level agent instructions (`AGENTS.md`) **strictly static** across builds. Never write build hashes, free-space counts, or NMI cycle logs into it.
- Put volatile allocations, perf logs, and status updates in separate on-demand docs (`MEMORY-MAP.md`, `PERF-LOG.md`, `STATUS.md`).

### Session Ordering & Concurrency
- **Read static references first:** Load RAM maps, bank indexes, and disassembly slices *before* editing code or running builds so the static prefix stays cached.
- **Parallelize safely:** Run read-only audits and independent subgame work (in isolated workspaces) in parallel.
- **Serialize shared state:** Never edit core assembly/linker files or run headless Mesen scenarios concurrently in the same workspace.
