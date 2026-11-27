-- DinoCrisis2PS1

require "disc-selection"

local ntsc_sku_map = {
	["en"] = {"SLUS01279.BIN"},
	["en-GB"] = {"SLUS01279.BIN"},
	["pt"] = {"SLUS01279.BIN"},
	["pt-BR"] = {"SLUS01279.BIN"},
	["pt-PT"] = {"SLUS01279.BIN"},
	["es"] = {"SLUS01279.BIN"},
	["es-MX"] = {"SLUS01279.BIN"},
	["fr"] = {"SLUS01279.BIN"},
	["fr-CA"] = {"SLUS01279.BIN"},
	["it"] = {"SLUS01279.BIN"},
	["de"] = {"SLUS01279.BIN"},
	["vi"] = {"SLUS01279.BIN"},
	["id"] = {"SLUS01279.BIN"},
	["zh-CN"] = {"SLUS01279.BIN"},
	["zh-Hans"] = {"SLUS01279.BIN"},
	["zh-TW"] = {"SLUS01279.BIN"},
	["zh-Hant"] = {"SLUS01279.BIN"},
	["th"] = {"SLUS01279.BIN"},
	["ko"] = {"SLUS01279.BIN"},
	["ja"] = {"SLUS01279.BIN"},
}

-- Use the NTSC map for both region preferences. English is the fallback.
RegisterDiscs(ntsc_sku_map, ntsc_sku_map)
