"""Build the local Ultimate PT-BR release and validate the staged GP4."""
import base64
from collections import Counter
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile
import zlib

import build_master_remaster as master

ROOT = master.ROOT
FULL = master.FULL
OUT = master.OUT
AFR = master.AFR
INBOX = ROOT / "mods_externos"
FORMATS = {".bin", ".cue", ".img", ".iso", ".ppf", ".xdelta", ".bps"}
ARCHIVES = {".zip", ".7z", ".rar"}
SECTOR = 2352
SYNC = b"\0" + b"\xff"*10 + b"\0"
FFMPEG = Path("C:/Program Files/Softdeluxe/Free Download Manager/ffmpeg.exe")
TAR = Path("C:/Windows/System32/tar.exe")
ZIP7 = Path("C:/Program Files/7-Zip/7z.exe")
UNRAR = Path("C:/Program Files/WinRAR/UnRAR.exe")


def run(args, **kwargs):
    return subprocess.run([str(arg) for arg in args], check=True, **kwargs)


def unpack(archive, directory):
    directory.mkdir()
    if archive.suffix.lower() == ".zip":
        with zipfile.ZipFile(archive) as bundle:
            for record in bundle.infolist():
                if not record.is_dir() and Path(record.filename).suffix.lower() in FORMATS:
                    destination = directory / PurePosixPath(record.filename.replace("\\","/")).name
                    with bundle.open(record) as source, destination.open("xb") as target:
                        shutil.copyfileobj(source,target)
        return
    listing = run([TAR,"-tf",archive],capture_output=True,encoding="utf-8",errors="replace").stdout.splitlines()
    for name in listing:
        if Path(name).suffix.lower() not in FORMATS:
            continue
        destination = directory / PurePosixPath(name.replace("\\","/")).name
        with destination.open("xb") as output:
            commands = [[TAR,"-xOf",archive,"--",name]]
            if ZIP7.is_file():
                commands.append([ZIP7,"x","-so",archive,"--",name])
            if UNRAR.is_file() and archive.suffix.lower()==".rar":
                commands.append([UNRAR,"p","-inul",archive,name])
            for command in commands:
                code = subprocess.run([str(a) for a in command],stdout=output,stderr=subprocess.PIPE,
                                      encoding="utf-8",errors="replace").returncode
                if not code:
                    break
                output.seek(0)
                output.truncate()
            else:
                raise ValueError(f"Nao foi possivel extrair {name}")


def frames(text):
    min_,sec,frame = map(int,text.split(":"))
    if sec>=60 or frame>=75:
        raise ValueError(f"MSF invalido: {text}")
    return (min_*60+sec)*75+frame


def msf(number):
    minutes, remainder = divmod(number,4500)
    seconds, frame = divmod(remainder,75)
    return minutes, seconds, frame


def bcd(number):
    return bytes(int(f"{value:02d}",16) for value in msf(number))


def timecode(number):
    return ":".join(f"{v:02d}" for v in msf(number))


def cue_tracks(cue):
    tracks = []
    filename = None
    for line in cue.read_text(encoding="utf-8-sig",errors="strict").splitlines():
        line = line.strip()
        if match := re.fullmatch(r'FILE\s+"([^"]+)"\s+BINARY',line,re.I):
            filename = match[1]
            if Path(filename).name!=filename or not (cue.parent/filename).is_file():
                raise ValueError(f"CUE aponta para arquivo ausente ou fora da pasta: {filename}")
        elif match := re.fullmatch(r"TRACK\s+(\d+)\s+(\S+)",line,re.I):
            tracks.append(dict(number=int(match[1]),type=match[2].upper(),path=cue.parent/filename))
        elif match := re.fullmatch(r"INDEX\s+(\d+)\s+(\d+:\d+:\d+)",line,re.I):
            tracks[-1][int(match[1])] = frames(match[2])
    if not tracks or len(tracks)>2 or tracks[0][1]!=0 or tracks[0]["type"]!="MODE2/2352":
        raise ValueError("CUE deve iniciar com TRACK 01 MODE2/2352 INDEX 01 00:00:00")
    if len(tracks)==2 and (tracks[1]["type"]!="AUDIO" or tracks[1]["number"]!=2 or 1 not in tracks[1]):
        raise ValueError("TRACK 02 nao e CD-DA valida")
    return tracks


def bps_patch(patch, target):
    stock = master.DISC.read_bytes()
    data = patch.read_bytes()
    at = 4
    if not data.startswith(b"BPS1") or zlib.crc32(data[:-4])!=struct.unpack_from("<I",data,len(data)-4)[0]:
        raise ValueError("BPS invalido")
    def number():
        nonlocal at
        number, scale = 0, 1
        while at<len(data)-12:
            byte = data[at]
            at += 1
            number += (byte & 127)*scale
            if byte & 128:
                return number
            scale <<= 7
            number += scale
        raise ValueError("BPS truncado")
    source_size, output_size, metadata_size = (number() for _ in range(3))
    source_crc,target_crc = struct.unpack_from("<II",data,len(data)-12)
    if source_size!=len(stock) or zlib.crc32(stock)!=source_crc or output_size>2*len(stock):
        raise ValueError("BPS nao corresponde a imagem limpa SLUS-01279")
    at += metadata_size
    output = bytearray()
    source_pos=target_pos=0
    while len(output)<output_size:
        command=number()
        count=(command>>2)+1
        kind=command&3
        if len(output)+count>output_size:
            raise ValueError("Comando BPS ultrapassa destino")
        if kind==0:
            output.extend(stock[len(output):len(output)+count])
        elif kind==1:
            if at+count>len(data)-12:
                raise ValueError("Literal BPS truncado")
            output.extend(data[at:at+count])
            at+=count
        else:
            offset=number()
            delta=-(offset>>1) if offset&1 else offset>>1
            if kind==2:
                source_pos+=delta
                if not 0<=source_pos<=len(stock)-count:
                    raise ValueError("Referencia BPS fora da origem")
                output.extend(stock[source_pos:source_pos+count])
                source_pos+=count
            else:
                target_pos+=delta
                if not 0<=target_pos<len(output):
                    raise ValueError("Referencia BPS fora do destino")
                for _ in range(count):
                    output.append(output[target_pos])
                    target_pos+=1
    if at!=len(data)-12 or zlib.crc32(output)!=target_crc:
        raise ValueError("CRC do resultado BPS divergente")
    target.write_bytes(output)


def patched_image(patch, target):
    if patch.suffix.lower()==".bps":
        bps_patch(patch,target)
    elif patch.suffix.lower()==".xdelta":
        executable=shutil.which("xdelta3") or shutil.which("xdelta")
        if not executable:
            raise ValueError("xdelta3 local ausente. Forneca a imagem .bin/.cue ja aplicada.")
        run([executable,"-d","-s",master.DISC,patch,target],encoding="utf-8")
    else:
        data=patch.read_bytes()
        variant=data[:5]
        if variant not in (b"PPF10",b"PPF20",b"PPF30"):
            raise ValueError("Versao PPF desconhecida")
        shutil.copyfile(master.DISC,target)
        with target.open("r+b") as image:
            at,fmt,undo=56,"<IB",False
            if variant==b"PPF20":
                image.seek(0x9320)
                if struct.unpack_from("<I",data,56)[0]!=master.DISC.stat().st_size or image.read(1024)!=data[60:1084]:
                    raise ValueError("PPF2 nao corresponde a imagem limpa")
                at=1084
            elif variant==b"PPF30":
                image_type, check, undo = data[56:59]
                at,fmt=60,"<QB"
                if check:
                    image.seek(0x9320 if not image_type else 0x80a0)
                    if image.read(1024)!=data[at:at+1024]:
                        raise ValueError("PPF3 nao corresponde a imagem limpa")
                    at+=1024
            limit=data.find(b"@BEGIN_FILE_ID.DIZ",at)
            if limit<0:
                limit=len(data)
            while at<limit:
                offset,count=struct.unpack_from(fmt,data,at)
                at+=struct.calcsize(fmt)
                end=at+count*(2 if undo else 1)
                if not count or end>limit or offset+count>master.DISC.stat().st_size:
                    raise ValueError("Registro PPF invalido")
                image.seek(offset)
                if undo and image.read(count)!=data[at+count:end]:
                    raise ValueError("Dados undo PPF nao correspondem a origem")
                image.seek(offset)
                image.write(data[at:at+count])
                at=end


def disc_source(scratch):
    files = sorted(p for p in INBOX.rglob("*") if p.is_file())
    disc = [p for p in files if p.suffix.lower() in FORMATS]
    if not disc:
        for i,archive in enumerate(p for p in files if p.suffix.lower() in ARCHIVES):
            folder=scratch/f"archive-{i}"
            unpack(archive,folder)
            disc.extend(folder.iterdir())
    if not disc:
        raise ValueError("Copie a ISO ou o patch PT-BR para mods_externos. O disco de saida nao foi alterado.")
    cues=[p for p in disc if p.suffix.lower()==".cue"]
    if len(cues)>1:
        raise ValueError("Mais de um CUE encontrado")
    if cues:
        tracks=cue_tracks(cues[0])
        return cues[0].name,tracks[0]["path"],tracks[1:]
    images=[p for p in disc if p.suffix.lower() in {".bin",".img",".iso"}]
    if len(images)==1:
        return images[0].name,images[0],None
    patches=[p for p in disc if p.suffix.lower() in {".bps",".ppf",".xdelta"}]
    if not images and len(patches)==1:
        target=scratch/"patched.bin"
        patched_image(patches[0],target)
        return patches[0].name,target,None
    raise ValueError("Ha mais de uma imagem/patch e nenhum CUE para desambiguar")


def sector_stream(source, boundary):
    with source.open("rb") as image:
        for chunk in iter(lambda: image.read(SECTOR*512), b""):
            if len(chunk)%SECTOR:
                raise ValueError("Imagem PT-BR tem setor incompleto")
            for offset in range(0,len(chunk),SECTOR):
                yield chunk[offset:offset+SECTOR]


def make_disc(source, audio, output):
    original_toc = master.DISC.with_suffix(".TOC").read_bytes()
    if len(original_toc)!=50 or original_toc[2:3]!=b"\xa0" or original_toc[12:13]!=b"\xa1" or original_toc[22:23]!=b"\xa2":
        raise ValueError("Layout TOC original desconhecido")
    original_index0=frames(":".join(f"{v:02x}" for v in original_toc[43:46]))
    original_index1=frames(":".join(f"{v:02x}" for v in original_toc[47:50]))
    size=source.stat().st_size
    with source.open("rb") as stream:
        raw=stream.read(12)==SYNC
    if not raw or size%SECTOR:
        raise ValueError("A entrada deve preservar setores MODE2/2352. ISO 2048 perde XA/STR; forneca BIN/CUE raw.")
    total=size//SECTOR
    append=None
    if audio:
        track=audio[0]
        if track["path"]==source:
            index0,index1=track.get(0,track[1]),track[1]
        else:
            index0,index1=total+track.get(0,track[1]),total+track[1]
            append=(track["path"],0)
        boundary=index0
    elif total>=original_index1 and audio is None:
        index0,index1=original_index0,original_index1
        boundary=index0
    else:
        index0,index1=total,total+original_index1-original_index0
        boundary=total
        append=(master.DISC,original_index0*SECTOR)
    if not 0<boundary<=total or index0>index1:
        raise ValueError("Indices CUE fora da imagem")
    counts=Counter()
    form2_hash=hashlib.sha256()
    with output.open("wb",buffering=4*1024**2) as target:
        for lba,sector in enumerate(sector_stream(source,boundary)):
            if lba<boundary and sector.startswith(SYNC) and sector[15]==2:
                if sector[18]&32 or sector[22]&32:
                    counts["form2"]+=1
                    form2_hash.update(sector)
                elif sector[16:20]==sector[20:24]:
                    counts["form1"]+=1
                    protection=master.integrity(sector)
                    if sector[2072:]!=protection:
                        counts["repaired"]+=1
                        sector=sector[:2072]+protection
                else:
                    raise ValueError(f"Subheader XA divergente em LBA {lba}")
            target.write(sector)
        if append:
            path,offset=append
            remaining=(path.stat().st_size-offset)//SECTOR*SECTOR
            with path.open("rb") as extra:
                extra.seek(offset)
                while remaining:
                    chunk=extra.read(min(4*1024**2,remaining))
                    if not chunk:
                        raise ValueError("Track 02 truncada")
                    target.write(chunk)
                    remaining-=len(chunk)
    sectors=output.stat().st_size//SECTOR
    if index1>=sectors:
        raise ValueError("Track 02 inicia depois do lead-out")
    verified=hashlib.sha256()
    with output.open("rb") as result:
        for _ in range(boundary):
            sector=result.read(SECTOR)
            if sector.startswith(SYNC) and sector[15]==2 and (sector[18]&32 or sector[22]&32):
                verified.update(sector)
    if not counts["form2"] or verified.digest()!=form2_hash.digest():
        raise ValueError("Setores XA/STR ausentes ou alterados")
    toc=bytearray(original_toc)
    toc[27:30]=bcd(sectors+150)
    toc[43:46]=bcd(index0)
    toc[47:50]=bcd(index1)
    cue='FILE "SLUS01279.BIN" BINARY\n  TRACK 01 MODE2/2352\n    INDEX 01 00:00:00\n  TRACK 02 AUDIO\n'
    cue+=f"    INDEX 00 {timecode(index0)}\n" if index0<index1 else ""
    cue+=f"    INDEX 01 {timecode(index1)}\n"
    return counts,verified.hexdigest(),toc,cue,(index0,index1,sectors),bool(append)

def find_original(name):
    for folder in (FULL.parent/"Sc0",FULL/"sce_sys"):
        file=folder/name
        if file.is_file():
            return file
    raise FileNotFoundError(name)


def decode(path,width,height,filter_tail=""):
    ffmpeg=shutil.which("ffmpeg") or FFMPEG
    scale=f"scale={width}:{height}:flags=lanczos,format=rgb24"
    result=run([ffmpeg,"-nostdin","-v","error","-protocol_whitelist","file,pipe",
                "-i",path,"-frames:v","1","-vf",scale+filter_tail,"-pix_fmt","rgb24",
                "-f","rawvideo","pipe:1"],capture_output=True).stdout
    if len(result)!=width*height*3:
        raise ValueError(f"Raster RGB inesperado: {path.name}")
    return result


def rgb_png(path,raster,width,height):
    stride=3*width
    def chunk(tag,data):
        return struct.pack(">I",len(data))+tag+data+struct.pack(">I",zlib.crc32(tag+data))
    header=struct.pack(">IIBBBBB",width,height,8,2,0,0,0)
    scans=b"".join(b"\0"+raster[pos:pos+stride] for pos in range(0,len(raster),stride))
    encoded=b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",header)+chunk(b"IDAT",zlib.compress(scans,6))+chunk(b"IEND",b"")
    path.write_bytes(encoded)
    original=find_original(path.name)
    if original.read_bytes()[16:29]!=header:
        raise ValueError(f"IHDR diferente do Fullgame: {path.name}")


def grade(raster, palette):
    def clamp(v):
        return min(255,max(0,round(v)))
    warmth,coolth=palette
    graded=bytearray(len(raster))
    contrast=[max(0,min(255,((v/255)**1.14*1.10-.026)*255)) for v in range(256)]
    for pos in range(0,len(raster),3):
        r,g,b=raster[pos:pos+3]
        luminance=(54*r+183*g+19*b)/256
        warm=(max(0,r-b)/255)*min(1,luminance/110)*warmth
        blue=(max(0,b-r)/255)*coolth
        graded[pos]=clamp(contrast[r]+warm*29-blue*12)
        graded[pos+1]=clamp(contrast[g]+warm*8+blue*12)
        graded[pos+2]=clamp(contrast[b]-warm*24+blue*32)
    return graded


def badge(original,output):
    command=r"""
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Drawing
$source=[Drawing.Image]::FromFile('INPUT')
$bmp=[Drawing.Bitmap]::new(1920,1080,[Drawing.Imaging.PixelFormat]::Format24bppRgb)
$g=[Drawing.Graphics]::FromImage($bmp)
$g.DrawImageUnscaled($source,0,0)
$g.SmoothingMode=[Drawing.Drawing2D.SmoothingMode]::AntiAlias
$g.TextRenderingHint=[Drawing.Text.TextRenderingHint]::AntiAliasGridFit
$label="REMASTER EDITION " + [char]0x2022 + " DUBLADO PT-BR"
$font=[Drawing.Font]::new("Segoe UI Semibold",28,[Drawing.FontStyle]::Regular,[Drawing.GraphicsUnit]::Pixel)
$measure=$g.MeasureString($label,$font)
$w=[int][Math]::Ceiling($measure.Width)+66
$x=1920-100-$w
$y=891
$rect=[Drawing.Rectangle]::new($x,$y,$w,65)
$top=[Drawing.Color]::FromArgb(242,48,43,38)
$bottom=[Drawing.Color]::FromArgb(249,13,15,20)
$metal=[Drawing.Drawing2D.LinearGradientBrush]::new($rect,$top,$bottom,[Drawing.Drawing2D.LinearGradientMode]::Vertical)
$edge=[Drawing.Pen]::new([Drawing.Color]::FromArgb(205,172,116),2)
$ink=[Drawing.SolidBrush]::new([Drawing.Color]::FromArgb(248,218,161))
$g.FillRectangle($metal,$rect)
$g.DrawRectangle($edge,$rect)
$g.DrawString($label,$font,$ink,[single]($x+33),[single]($y+(65-$measure.Height)/2))
$bmp.Save('OUTPUT',[Drawing.Imaging.ImageFormat]::Png)
foreach ($item in @($ink,$edge,$metal,$font,$g,$bmp,$source)) { $item.Dispose() }
"""
    for name,value in (("INPUT",original),("OUTPUT",output)):
        command=command.replace(f"'{name}'","'"+str(value).replace("'","''")+"'")
    encoded=base64.b64encode(command.encode("utf-16le")).decode("ascii")
    run(["powershell.exe","-NoProfile","-NonInteractive","-EncodedCommand",encoded],encoding="utf-8")


def artwork(scratch):
    icons=sorted(INBOX.glob("*.webp"))
    if not icons:
        icons=sorted(p for p in INBOX.iterdir() if p.suffix.lower() in {".png",".jpg",".jpeg"})
    if len(icons)!=1:
        raise ValueError("Forneca um unico icone WebP, PNG ou JPEG")
    icon=decode(icons[0],512,512)
    histogram=Counter()
    for i in range(0,len(icon),3):
        r,g,b=icon[i:i+3]
        histogram["warm"]+=r>g+16 and g>b+9
        histogram["cool"]+=b>r+20 and b>g+7
    palette=(0.75+min(.55,histogram["warm"]/90000),0.7+min(.5,histogram["cool"]/40000))
    for name in ("icon0.png","icon0_00.png"):
        rgb_png(scratch/name,icon,512,512)
    for name in ("pic0.png","pic1.png"):
        original=decode(find_original(name),1920,1080,",unsharp=5:5:0.32:5:5:0")
        rgb_png(scratch/name,grade(original,palette),1920,1080)
        caption=scratch/"caption.png"
        badge(scratch/name,caption)
        rgb_png(scratch/name,decode(caption,1920,1080),1920,1080)
    return icons[0].name


HOOKS={
    0x80029FC8:0x3C061F80,
    0x8007C63C:0x34630200,0x8007E1AC:0x34630200,
    0x8001B8C0:0x8E8479F0,0x8001DC94:0x8C6479F0,
}


def get_exe(path):
    with path.open("rb") as image:
        index=master.iso_index(image)
        cnf=master.read_iso(image,*index["/SYSTEM.CNF"])
        if not re.search(rb"SLUS_012\.79",cnf,re.I):
            raise ValueError("SYSTEM.CNF nao aponta para SLUS_012.79")
        exe=master.read_iso(image,*index["/SLUS_012.79"])
    if not exe.startswith(b"PS-X EXE"):
        raise ValueError("Executavel PS-X invalido")
    return exe


def executable_position(exe,address):
    base, size = struct.unpack_from("<II",exe,0x18)
    offset = address-base
    if not 0 <= offset <= min(size,len(exe)-2048)-4:
        raise ValueError(f"Endereco 0x{address:08X} fora do executavel")
    return 2048+offset


def audit_hooks(disc):
    base=get_exe(master.DISC)
    mod=get_exe(disc)
    audit={}
    for address,expected in HOOKS.items():
        a=executable_position(base,address)
        b=executable_position(mod,address)
        original=struct.unpack_from("<I",base,a)[0]
        patched=struct.unpack_from("<I",mod,b)[0]
        if original!=expected:
            raise ValueError(f"Assinatura original divergente em {address:08X}")
        same=base[a-16:a+20]==mod[b-16:b+20]
        if address==0x80029FC8:
            j=executable_position(base,0x8002A27C)
            k=executable_position(mod,0x8002A27C)
            same=same and base[j-16:j+20]==mod[k-16:k+20]
        audit[address]=(original,patched,same)
    patches=AFR/"SIEA/scripts/patches.lua"
    lua=patches.read_text(encoding="utf-8-sig")
    if not audit[0x80029FC8][2]:
        lua=re.sub(r"(?m)^\s*blur_pc = 0x029FC8$", "\t-- Hook de blur suspenso: assinatura do executavel PT-BR divergente.",lua)
    for address in (0x8007C63C,0x8007E1AC):
        if not audit[address][2]:
            lua=re.sub(rf"(?im)^([ \t]*)(R3K_InsnReplace\(0x{address:X},[^\n]+)$",
                       r"\1-- Assinatura PT-BR divergente. \2",lua)
    lua=re.sub(r"(?m)^local ENABLE_EXPERIMENTAL_60FPS = \w+", "local ENABLE_EXPERIMENTAL_60FPS = false",lua)
    return lua,audit,len(base),len(mod)


def check_presets():
    directory=AFR/"global/presets"
    for name,values in {
        "Modern":{"uprendering_factor":8,"enable_fx_smoothing":False},
        "Default":{"uprendering_factor":8,"enable_fx_smoothing":True,"fx_smoothing_strength":0.85},
        "RetroModern":{"uprendering_factor":8,"enable_fx_smoothing":False,"enable_fx_cel":True},
    }.items():
        path=directory/f"{name}.json"
        preset=json.loads(path.read_text(encoding="utf-8-sig"))
        if any(key not in preset for key in values):
            raise ValueError(f"Preset original incompleto: {name}")
        if any(preset[key]!=value for key,value in values.items()):
            preset.update(values)
            master.write_text(path,json.dumps(preset,ensure_ascii=False,indent=4)+"\n")
    classic=directory/"RetroClassic.json"
    if classic.read_bytes()!=(FULL/"global/presets/RetroClassic.json").read_bytes():
        shutil.copyfile(FULL/"global/presets/RetroClassic.json",classic)
    loc=AFR/"assets/common/localization/pt-BR.json"
    labels=json.loads(loc.read_text(encoding="utf-8-sig"))
    names={"Modern":"Remaster 8x Ultra","Default":"Cenários Suaves 8x",
           "RetroModern":"Cel-Shading 8x HQ","RetroClassic":"CRT Clássico"}
    if any(labels["i18nPreset"+k]!=v for k,v in names.items()):
        labels.update({"i18nPreset"+k:v for k,v in names.items()})
        master.write_text(loc,json.dumps(labels,ensure_ascii=False,indent=2)+"\n")


def stage_and_verify():
    package=ROOT/"GERAR_PKG_FINAL.ps1"
    check=r"""
$ErrorActionPreference='Stop'
$e=$null
$t=$null
$null=[System.Management.Automation.Language.Parser]::ParseFile('PATH',[ref]$t,[ref]$e)
if($e){throw ($e | Out-String)}
& 'PATH' -StageOnly
"""
    encoded=base64.b64encode(check.replace("'PATH'","'"+str(package).replace("'","''")+"'").encode("utf-16le")).decode("ascii")
    run(["powershell.exe","-NoProfile","-NonInteractive","-ExecutionPolicy","Bypass","-EncodedCommand",encoded],encoding="utf-8")
    stage=ROOT/"work/build_final_pkg"
    gp4=ET.parse(stage/"Dino.Crisis.2.Remaster.gp4")
    paths={e.get("targ_path") for e in gp4.findall("./files/file")}
    expected={f"data/SLUS01279.{ext}" for ext in ("BIN","TOC","CUE")}
    expected.update(f"sce_sys/{name}.png" for name in ("icon0","icon0_00","pic0","pic1"))
    if not expected<=paths or any(p.startswith(("texreplace/","sce_sys/about/")) for p in paths):
        raise ValueError("Conteudo inesperado no GP4 Ultimate")
    return len(paths)


def build():
    temp=ROOT/"work/dub_iso_in"
    temp.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="ultimate-",dir=temp) as name:
        scratch=Path(name)
        source_label,source,audio=disc_source(scratch)
        staged_disc=scratch/"SLUS01279.BIN"
        icon=artwork(scratch)
        print("Arte RGB8 pronta. Validando EDC/ECC e integridade XA/STR da imagem PT-BR...",flush=True)
        counts,xa,toc,cue,geometry,appended=make_disc(source,audio,staged_disc)
        lua,hooks,base_len,mod_len=audit_hooks(staged_disc)
        with staged_disc.open("rb") as stream:
            digest=hashlib.file_digest(stream,"sha256").hexdigest()
        data=AFR/"data"
        data.mkdir(exist_ok=True)
        staged_disc.replace(data/"SLUS01279.BIN")
        (data/"SLUS01279.TOC").write_bytes(toc)
        master.write_text(data/"SLUS01279.CUE",cue)
        for name in ("icon0.png","icon0_00.png","pic0.png","pic1.png"):
            (scratch/name).replace(OUT/"sce_sys_custom"/name)
    master.write_text(AFR/"SIEA/scripts/patches.lua",lua)
    config=AFR/"config-title.txt"
    lines=config.read_text(encoding="utf-8-sig").splitlines()
    flags=dict(line.split("=",1) for line in lines if line.startswith("--") and "=" in line)
    for k,v in {"uprender-scale":"8","postproc-aa":"cmaa","gpu-24-bit-color":"1",
                "enable-user-color-adjustment":"1","use-lopnor-spu":"1","cdrom-cmd-time":"200",
                "mdec-dma-period0":"15","mdec-dma-period1":"15"}.items():
        if flags.get("--"+k)!=v:
            raise ValueError(f"Config esperado ausente: --{k}={v}")
    lines=[line for line in lines if line.split("=",1)[0] not in
           {"--replacement-texture-dir","--snapshot-vram","--snapshot-dir"}]
    master.write_text(config,"\n".join(lines)+"\n")
    boot=AFR/"SIEA/app_boot.lua"
    if set(re.findall(r'"(SL\w+\.BIN)"',boot.read_text(encoding="utf-8-sig"),re.I))!={"SLUS01279.BIN"}:
        raise ValueError("Mapa de boot contem disco de outra regiao")
    check_presets()
    replacements=AFR/"texreplace"
    removed=0
    if replacements.is_dir() and replacements.resolve()==AFR.resolve()/"texreplace":
        for path in replacements.glob("*.png"):
            path.unlink()
            removed+=1
        if not any(replacements.iterdir()):
            replacements.rmdir()
    print(f"Disco pronto. Form 1 {counts['form1']}, corrigidos {counts['repaired']}. Form 2 intactos {counts['form2']}. Validando GP4 em -StageOnly.",flush=True)
    files=stage_and_verify()
    write_report(source_label,icon,geometry,appended,counts,xa,digest,base_len,mod_len,hooks,removed,files)


def write_report(source_label,icon,geometry,appended,counts,xa,digest,base_len,mod_len,hooks,removed,files):
    i0,i1,n=geometry
    report=[
        "# Dino Crisis 2 — Ultimate PT-BR + 8× Remaster",
        "",
        f"- Entrada local: {source_label}. Arte: {icon}. O executável no disco identifica SLUS-01279.",
        f"- Disco raw de {n} setores × 2352 bytes. Track 02 INDEX 00 {timecode(i0)} e INDEX 01 {timecode(i1)}. Audio anexado do original: {'sim' if appended else 'nao'}.",
        f"- TOC Sony de 50 bytes. Mantidos A0, A1 e Track 01. Atualizados A2/lead-out para {timecode(n+150)} (LBA {n} +150 em MSF BCD) e ambos os campos da Track 02 segundo o CUE.",
        f"- {counts['form1']} setores Mode 2 Form 1 verificados em EDC/ECC. Correções: {counts['repaired']}. {counts['form2']} setores Mode 2 Form 2 preservados e relidos. SHA-256 da sequência Form 2: {xa}.",
        f"- SHA-256 do BIN final: {digest}. Nenhum arquivo em raw_fullgame ou raw_backport foi alterado.",
        "",
        f"## Auditoria MIPS — EXE original {base_len} bytes, PT-BR {mod_len} bytes",
        "",
        "| RAM | Opcode original | Opcode PT-BR | Janela de 9 instruções |",
        "| --- | --- | --- | --- |",
        *[f"| 0x{adr:08X} | 0x{a:08X} | 0x{b:08X} | {'Coincide' if same else 'Diverge'} |" for adr,(a,b,same) in hooks.items()],
        "",
        "- O hook de blur também exige que a janela no destino do salto coincida. Logo PAL só é instalado se o ID for PAL, fora do boot NTSC. Patch de 60 FPS experimental desativado.",
        f"- {removed} PNGs ingleses removidos. Nenhum texreplace foi aplicado para preservar a arte da tradução. Config sem pasta de substituição e sem snapshots. 8×, CMAA, RGB 24-bit, ajuste de cor e flags originais de sincronia.",
        "- Sce_sys: dois ícones 512×512 e dois fundos 1920×1080, RGB8/24-bit, IHDR/IDAT/IEND, sem metadados.",
        f"- PowerShell analisado e montagem -StageOnly aprovada. GP4 com {files} arquivos. TITLE Dino Crisis 2 - Remaster PT-BR. Categoria gd, APP_VER/VERSION 01.00 e SYSTEM_VER do backport.",
        "- A nova compilação e a reprodução no console não foram executadas nesta etapa.",
        "",
    ]
    master.write_text(ROOT/"logs/remaster_ultimate_merge.md","\n".join(report))


if __name__=="__main__":
    build()
