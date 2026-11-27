# 🦖 Dino Crisis 2 — PS4 Remaster Edition (Dublado & Legendado PT-BR)

![Platform](https://img.shields.io/badge/Plataforma-PS4%20(GoldHEN)-003791?style=for-the-badge&logo=playstation)
![Resolution](https://img.shields.io/badge/Render%203D-8x%20(2560x1920)%20%2B%20CMAA-success?style=for-the-badge)
![Language](https://img.shields.io/badge/Idioma-100%25%20Dublado%20%26%20Legendado%20PT--BR-yellow?style=for-the-badge)
![Release](https://img.shields.io/badge/Versão-v1.0%20Stable-informational?style=for-the-badge)

Pipeline de engenharia, patches MIPS/Lua, presets gráficos calibrados e automação de reempacotamento para transformar o lançamento clássico de **Dino Crisis 2** no PlayStation 4 (`CUSA59651` / motor oficial **PS1HD / Syrup**) em uma edição definitiva em **alta definição (8×)** totalmente **Dublada e Legendada em Português do Brasil**.

![Decorative](assets/preview_dashboard.jpg)

---

## ✨ Melhorias Técnicas Implementadas (v1.0)

Diferente da versão original da PS Store — que opera em baixa escala interna, apresenta forte granulação de *dithering* de 15 bits e derruba o jogo para o disco europeu **50 Hz PAL** (17% mais lento) quando o console está em Português — esta versão aplica seis intervenções diretas no pacote:

| Camada | Comportamento Original (`CUSA59651`) | Remaster Edition PT-BR (`v1.0`) |
| :--- | :--- | :--- |
| ** Geometria 3D (Up-Render)** | Escala baixa com filtro de suavização borrando modelos | **Super-resolução nativa 8× (`2560×1920`)** com nitidez total em modelos, armas e dinossauros |
| **Anti-Aliasing** | Desativado (bordas poligonais serrilhadas) | **`CMAA` (Conservative Morphological Anti-Aliasing)** ativo via pós-processamento da GPU |
| **Profundidade de Cor & Dithering** | 15-bit com malha quadriculada visível na TV | **True Color 24-bit** + **Anti-Dithering MIPS** via hooks em `0x8007C63C` e `0x8007E1AC` (`GP0 E1h` bit 9 = 0) |
| **Frequência & Velocidade** | Cai para 50 Hz PAL quando o PS4 está em PT-BR | **Boot NTSC-U 60 Hz (`SLUS-01279`) travado** em qualquer idioma do sistema |
| **Áudio, Vídeo CGI & CD-ROM XA** | Apenas inglês sem legendas nas CGIs | Preservação bit-a-bit de setores **Mode 2 Form 2 (`XA`/`STR`)**, validação **EDC/ECC Reed-Solomon** em Form 1 e recálculo binário de **LBA/MSF no `.TOC`** |
| **Empacotamento & Dashboard** | Jogo base + Patch separado ou dependência de FTP/AFR | **FPKG Único Autônomo** (`v1.01` + Backport integrados) com ícone `512×512` e painel `1920×1080` customizados |

### 🎨 Perfis Visuais Calibrados no Menu *Options*
* **Remaster 8x Ultra (`Modern.json`):** Renderização 8× pura (`fx_smoothing = false`) com contraste e gama ajustados — máxima nitidez nos modelos 3D da Regina, Dylan, armas e dinossauros.
* **Cenários Suaves 8x (`Default.json`):** Mantém o 3D em 8× e ativa suavização dedicada (`0.85`) para atenuar os pixels dos cenários 2D pré-renderizados (`320×240`) e macroblocos das CGIs.
* **Cel-Shading 8x HQ (`RetroModern.json`):** Contornos marcados e posterização limpa em alta resolução.
* **CRT Clássico (`RetroClassic.json`):** Simulação fiel de linhas de varredura de TV de tubo.

---

## 🙌 Créditos e Agradecimentos Especiais (Tradução & Dublagem)

Este projeto de engenharia no PS4 só ganha vida em nosso idioma graças ao trabalho extraordinário de localização, *romhacking* e dublagem realizado pela comunidade brasileira sobre o clássico de PS1 (`SLUS-01279`). Todo o reconhecimento e gratidão aos autores originais:

* 🎙️ **[Equipe Nemesis Fandubs](https://www.youtube.com/@NemesisFandubs):** Direção, atuação e produção completa da dublagem em Português do Brasil nas cenas CGI e comunicações de rádio.
* 🛠️ **Gledson999:** *ROMHacking*, tradução 100% dos textos, *Dino Files*, loja e diálogos, legendagem dos vídeos `.STR` e edição gráfica das telas e placas 2D em português.
* ⚙️ **Denim:** Engenharia em Assembly MIPS (`SLUS_012.79`) para expansão de fontes acentuadas e reindexação de ponteiros.
* 🤝 **Luke & Mumm-Ra:** Suporte técnico essencial no mapeamento de ponteiros *hardcoded*.
* 🔗 **Diego Alves (Diego Shark):** Port, adaptação técnica e unificação da dublagem da Nemesis Fandubs com a tradução completa do Gledson999 no PS1.

> 💡 *Não deixe de apoiar e acompanhar os canais oficiais das equipes responsáveis pela localização!*

---

## 🚀 Como Construir o Seu `.pkg` (Passo a Passo)

> ⚠️ **Aviso Legal:** Este repositório **NÃO contém** jogos comerciais, arquivos `.pkg`, imagens `.bin`/`.iso`, executáveis da Sony (`eboot.bin`) nem ferramentas proprietárias de SDK. Você deve utilizar o dump legítimo do seu próprio jogo no PS4 e baixar o patch/ISO de localização diretamente nas páginas oficiais dos criadores.

### Pré-requisitos no PC (Windows)
1. Python 3.10+ (com `Pillow` para processamento das artes `sce_sys`).
2. Dump extraído do jogo base `CUSA59651` em `work/raw_fullgame/` e atualização/backport `v1.01` em `work/raw_backport/`.
3. Localização PT-BR de **Dino Crisis 2 (`SLUS-01279` — Versão 2023 Dublada + Legendada)** colocada dentro da pasta `mods_externos/`.
4. Ferramenta de empacotamento `orbis-pub-cmd.exe` configurada localmente no seu ambiente.

### Compilação Automatizada
1. Execute o pipeline Python para validar setores CD-ROM XA, sincronizar o arquivo `.TOC`, auditar os *hooks* MIPS do `patches.lua` e formatar as artes em RGB 24-bit estrito (`IHDR/IDAT/IEND`):
   ```powershell
   python scripts/master_ultimate_merge.py
   ```
2. Gere o instalador `.pkg` único autônomo via PowerShell:
   ```powershell
   powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\GERAR_PKG_FINAL.ps1
   ```
3. Instale o `.pkg` resultante no PS4 via **GoldHEN → Debug Settings → Package Installer**.
4. Dentro do jogo, abra **Options → Configurações**, selecione o perfil **Remaster 8x Ultra** (ou **Cenários Suaves 8x**) e ative **Zoom panorâmico** em *Taxa de proporção*.

### Alternativa Rápida (Sem Recompilar PKG — via GoldHEN AFR)
Caso já tenha o jogo `CUSA59651` instalado no PS4 e utilize o plugin `afr.prx` do GoldHEN, basta transferir os arquivos gerados em `output/PS4_Remaster/AFR/CUSA59651/` via FTP (FileZilla) diretamente para `/data/GoldHEN/AFR/CUSA59651/` no console.

---

## 🛣️ Roadmap (Em Pesquisa — Engine v2.0)
* [x] **v1.0:** Super-resolução 8×, CMAA, 24-bit Anti-Dithering, 60 Hz NTSC forçado, integração 100% Dublado + Legendado PT-BR e FPKG autônomo.
* [ ] **v2.0 (Experimental):** Engenharia reversa x86-64 no `TexCache` (`Multi-CLUT` 64-bit + preservação de bit `STP`) e *streaming* sob demanda para suporte a pacotes de texturas HD externas.

---

## 📄 Licença
Os scripts de automação, ferramentas em Python/PowerShell e arquivos de configuração deste repositório são distribuídos sob a licença **MIT**. Todos os direitos de *Dino Crisis 2* pertencem à **Capcom Co., Ltd.**