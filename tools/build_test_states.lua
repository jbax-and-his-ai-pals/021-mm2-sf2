-- Deterministic F1-F10 save-state generator & validator for play/mm2_sf2.nes
-- Invoked via: Mesen.exe --testrunner play/mm2_sf2.nes tools/build_test_states.lua
-- Reads configuration from build/test-pack/runner_config.lua

local cfg = dofile("build/test-pack/runner_config.lua")
local MODE = cfg.mode or "generate"
local OUT_DIR = cfg.out_dir or "build/test-pack"
local ROM_STEM = cfg.rom_stem or "mm2_sf2"

-- RAM addresses from build/mm2_sf2.sym.json
local ADDR_STAGE_VAR        = 0x002A
local ADDR_WEAPONS_UNLOCKED = 0x009A
local ADDR_EQUIPPED_WEAPON  = 0x00A9
local ADDR_CHECKPOINT_VAR   = 0x00B0
local ADDR_P1_FIGHTER       = 0x06E0

local CHECKPOINTS = {
  { slot = 1,  kind = "title",   label = "Title Screen" },
  { slot = 2,  kind = "charsel", label = "Character Select (5x2 World Warriors)" },
  { slot = 3,  kind = "vs",      label = "VS Matchup Screen (Mega Man vs Heat Man)" },
  { slot = 4,  kind = "boss",    fighter = 0, stage = 0, weap_mask = 0x00, weap_id = 0x00, label = "Boss: Mega Man (P-Buster) vs Heat Man" },
  { slot = 5,  kind = "boss",    fighter = 1, stage = 1, weap_mask = 0x01, weap_id = 0x01, label = "Boss: Heat Man (Atomic Fire) vs Air Man" },
  { slot = 6,  kind = "boss",    fighter = 2, stage = 2, weap_mask = 0x02, weap_id = 0x02, label = "Boss: Air Man (Air Shooter) vs Wood Man" },
  { slot = 7,  kind = "boss",    fighter = 3, stage = 3, weap_mask = 0x04, weap_id = 0x03, label = "Boss: Wood Man (Leaf Shield) vs Bubble Man" },
  { slot = 8,  kind = "boss",    fighter = 5, stage = 5, weap_mask = 0x10, weap_id = 0x05, label = "Boss: Quick Man (Boomerang) vs Flash Man" },
  { slot = 9,  kind = "boss",    fighter = 7, stage = 7, weap_mask = 0x40, weap_id = 0x07, label = "Boss: Metal Man (Metal Blade) vs Crash Man" },
  { slot = 10, kind = "boss",    fighter = 9, stage = 0, weap_mask = 0x01, weap_id = 0x01, label = "Boss: Dr. Wily (Wily Tech) vs Heat Man" },
}

local function state_path(slot)
  return OUT_DIR .. "/" .. ROM_STEM .. "_" .. tostring(slot) .. ".mss"
end

local function write_file_bytes(path, data)
  local f, err = io.open(path, "wb")
  if not f then
    error("Failed to open " .. path .. " for writing: " .. tostring(err))
  end
  f:write(data)
  f:close()
end

local function read_file_bytes(path)
  local f, err = io.open(path, "rb")
  if not f then
    error("Failed to open " .. path .. " for reading: " .. tostring(err))
  end
  local data = f:read("*all")
  f:close()
  return data
end

-- ============================================================================
-- VALIDATE MODE
-- ============================================================================
if MODE == "validate" then
  local val_idx = 1
  local val_wait = 0
  local loaded = false

  local function on_end_frame_validate()
    if val_idx > #CHECKPOINTS then
      emu.log("All " .. tostring(#CHECKPOINTS) .. " save states validated successfully.")
      emu.stop(0)
      return
    end

    local cp = CHECKPOINTS[val_idx]
    if not loaded then
      local path = state_path(cp.slot)
      local data = read_file_bytes(path)
      if #data < 64 then
        emu.log("ERROR: Savestate too small: " .. path)
        emu.stop(1)
        return
      end
      emu.loadSavestate(data)
      loaded = true
      val_wait = 5
      return
    end

    if val_wait > 0 then
      val_wait = val_wait - 1
      return
    end

    if cp.kind == "boss" then
      local f = emu.read(ADDR_P1_FIGHTER, emu.memType.nesMemory)
      local stg = emu.read(ADDR_STAGE_VAR, emu.memType.nesMemory)
      local chk = emu.read(ADDR_CHECKPOINT_VAR, emu.memType.nesMemory)
      local wmask = emu.read(ADDR_WEAPONS_UNLOCKED, emu.memType.nesMemory)
      local wid = emu.read(ADDR_EQUIPPED_WEAPON, emu.memType.nesMemory)
      if f ~= cp.fighter or stg ~= cp.stage or chk ~= 2 or wmask ~= cp.weap_mask or wid ~= cp.weap_id then
        emu.log(string.format(
          "ERROR: Slot %d (%s) mismatch: fighter=%d(exp %d) stage=%d(exp %d) chk=%d(exp 2) mask=0x%02X(exp 0x%02X) wid=%d(exp %d)",
          cp.slot, cp.label, f, cp.fighter, stg, cp.stage, chk, wmask, cp.weap_mask, wid, cp.weap_id
        ))
        emu.stop(1)
        return
      end
    end

    emu.log(string.format("OK Slot %d: %s", cp.slot, cp.label))
    val_idx = val_idx + 1
    loaded = false
  end

  emu.addEventCallback(on_end_frame_validate, emu.eventType.endFrame)
  return
end

-- ============================================================================
-- GENERATE MODE
-- ============================================================================
local cp_idx = 1
local phase = "boot_wait"
local frame_in_phase = 0
local total_frames_in_cp = 0
local MAX_FRAMES_PER_CP = 3600

local nav_queue = {}
local nav_wait = 0
local pad_state = {}

local function clear_pad()
  pad_state = {
    up = false, down = false, left = false, right = false,
    a = false, b = false, start = false, ["select"] = false,
  }
end

local function build_nav_queue(fighter_idx)
  local q = {}
  local row = math.floor(fighter_idx / 5)
  local col = fighter_idx % 5
  for _ = 1, row do
    table.insert(q, "down")
  end
  for _ = 1, col do
    table.insert(q, "right")
  end
  return q
end

local function save_current_cp(cp)
  local data = emu.saveSavestate()
  local path = state_path(cp.slot)
  write_file_bytes(path, data)
  emu.log(string.format("Saved Slot %d (%d bytes): %s -> %s", cp.slot, #data, cp.label, path))
end

local function advance_cp()
  cp_idx = cp_idx + 1
  if cp_idx > #CHECKPOINTS then
    emu.log("All " .. tostring(#CHECKPOINTS) .. " save states generated.")
    emu.stop(0)
    return
  end
  phase = "boot_wait"
  frame_in_phase = 0
  total_frames_in_cp = 0
  nav_queue = {}
  nav_wait = 0
  clear_pad()
  emu.reset()
end

local function on_input_polled()
  emu.setInput(pad_state, 0)
end

local function on_end_frame()
  if cp_idx > #CHECKPOINTS then
    return
  end

  local cp = CHECKPOINTS[cp_idx]
  frame_in_phase = frame_in_phase + 1
  total_frames_in_cp = total_frames_in_cp + 1
  if total_frames_in_cp > MAX_FRAMES_PER_CP then
    emu.log(string.format("ERROR: Timeout generating Slot %d (%s) in phase %s", cp.slot, cp.label, phase))
    emu.stop(1)
    return
  end

  clear_pad()

  if phase == "boot_wait" then
    if frame_in_phase >= 120 then
      if cp.kind == "title" then
        save_current_cp(cp)
        advance_cp()
      else
        phase = "title_start"
        frame_in_phase = 0
      end
    end

  elseif phase == "title_start" then
    if frame_in_phase <= 3 then
      pad_state.start = true
    elseif frame_in_phase >= 35 then
      phase = "diff_start"
      frame_in_phase = 0
    end

  elseif phase == "diff_start" then
    if frame_in_phase <= 3 then
      pad_state.start = true
    elseif frame_in_phase >= 60 then
      if cp.kind == "charsel" then
        save_current_cp(cp)
        advance_cp()
      else
        nav_queue = build_nav_queue(cp.fighter or 0)
        nav_wait = 0
        phase = "charsel_nav"
        frame_in_phase = 0
      end
    end

  elseif phase == "charsel_nav" then
    if #nav_queue == 0 then
      phase = "charsel_confirm"
      frame_in_phase = 0
    elseif nav_wait > 0 then
      nav_wait = nav_wait - 1
    else
      local dir = table.remove(nav_queue, 1)
      pad_state[dir] = true
      nav_wait = 12
    end

  elseif phase == "charsel_confirm" then
    if frame_in_phase <= 3 then
      pad_state.start = true
    elseif frame_in_phase >= 30 then
      if cp.kind == "vs" then
        save_current_cp(cp)
        advance_cp()
      else
        phase = "vs_skip"
        frame_in_phase = 0
      end
    end

  elseif phase == "vs_skip" then
    if frame_in_phase <= 3 then
      pad_state.start = true
    elseif frame_in_phase >= 180 then
      local chk = emu.read(ADDR_CHECKPOINT_VAR, emu.memType.nesMemory)
      if chk == 2 then
        save_current_cp(cp)
        advance_cp()
      elseif frame_in_phase >= 300 then
        emu.log(string.format("ERROR: Slot %d (%s) did not reach checkpoint 2 (got %d)", cp.slot, cp.label, chk))
        emu.stop(1)
      end
    end
  end
end

emu.addEventCallback(on_input_polled, emu.eventType.inputPolled)
emu.addEventCallback(on_end_frame, emu.eventType.endFrame)
