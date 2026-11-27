print ("---------------------------------------------------------------------------------------")
print ("- NOTE: OPENING PATCHES.LUA------------------------------------------------------------")
print ("---------------------------------------------------------------------------------------")


local id = EM_GetLegacyTitleId()
id = string.sub(id, 5) -- just need the identifying numbers


if id == "01279" then --SIEA
	print ("SIEA REGION!")
	blur_pc = 0x029FC8
	blur_jumpto = 0x02A27C
elseif id == "86627" then
	print ("SIEJ REGION!")
	blur_pc = 0x2A00C
	blur_jumpto = 0x2A2C0
elseif id == "03221" then
	print ("SIEE-ENGB REGION!")
	blur_pc = 0x029FFC
	blur_jumpto = 0x2A2B0
	video_pc = 0x800D6294
elseif id == "03222" then
	print ("SIEE-FR REGION!")
	blur_pc = 0x029FF8
	blur_jumpto = 0x02A2AC
	video_pc = 0x800D6294
elseif id == "03223" then
	print ("SIEE-DE REGION!")
	blur_pc = 0x029FF8
	blur_jumpto = 0x02A2AC
	video_pc = 0x800D6294
elseif id == "03224" then
	print ("SIEE-IT REGION!")
	blur_pc = 0x029FF8
	blur_jumpto = 0x02A2AC
	video_pc = 0x800D6294
elseif id == "03225" then
	print ("SIEE-ES REGION!")
	blur_pc = 0x029FF8
	blur_jumpto = 0x02A2AC
	video_pc = 0x800D6294
else
	print("UNKNOWN REGION!!")
end

--Removes the screen buffer blur effect from cutscenes
function jumpScreenEffect()
	R3K_SetPC(blur_jumpto)
end

blur_opcode = 0x3c061f80
if blur_pc then
	R3K_AddHook(blur_pc, blur_opcode, jumpScreenEffect)
end

--Skip Virgin logo
if video_pc then
	R3K_InsnReplace(video_pc, 0x2404000B, 0x240400FF)
end

local ENABLE_ANTI_DITHER = true
local ENABLE_EXPERIMENTAL_60FPS = false

-- Stop setting GP0(E1h) bit 9 in the SDK environment and packet builders.
if id == "01279" and ENABLE_ANTI_DITHER then
	R3K_InsnReplace(0x8007C63C, 0x34630200, 0x34630000)
	R3K_InsnReplace(0x8007E1AC, 0x34630200, 0x34630000)
end

-- VSync(0) waits for a single VBlank. The game still uses its old timing
-- value for a per-frame counter. Faster iteration can speed up gameplay
-- or animations. Keep disabled for normal play.
local function apply_experimental_60fps()
	R3K_InsnReplace(0x8001B8C0, 0x8E8479F0, 0x24040000)
	R3K_InsnReplace(0x8001DC94, 0x8C6479F0, 0x24040000)
end

if id == "01279" and ENABLE_EXPERIMENTAL_60FPS then
	apply_experimental_60fps()
end
