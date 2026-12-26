# Compatibility

What Aurora was measured on (**recommended**: the owner's machine), and what is expected to work.
"Measured" means run here, with the measurement named; everything else is marked as not measured.

## Recommended stack (measured, 2026-10-01)

| layer | version | how it is installed | evidence |
|---|---|---|---|
| OS | Ubuntu 26.04 LTS, kernel 7.0.0-34-generic | — | all services, tests |
| GPUs | 2 × NVIDIA GeForce RTX 5060 Ti 16 GB (Blackwell, compute capability 12.0) | — | M23, M28 |
| NVIDIA driver | **595-open (595.99.02 since 8 Oct, CUDA 13.2; 595.91.07 before)**; 580-server-open (580.178.04, CUDA 13.0) also measured | Ubuntu's signed, precompiled modules (`linux-modules-nvidia-*-generic`), never NVIDIA's driver packages | `sys_nvidia.sh verify`; M34: 112.4 tok/s on 595, 112.3 on 580 |
| CUDA toolkit | 13.4 (`cuda-toolkit-13-4`) from NVIDIA's ubuntu2604 repository, toolkit only, apt pin against NVIDIA drivers | `sys_nvidia.sh toolkit` | M34 |
| llama.cpp | commit 20dfac565 (21 Dec; 7778de0c3 of 23 Nov kept as bin.2026-11-23, 7fee178 as bin.previous), built for sm_120 with CUDA 13.4, RUNPATH $ORIGIN; from N193 updated weekly by Aurora after a trial (sys_llama_update) | `sys_nvidia.sh llama`; then sys_llama_update | M473: 119.0 / 117.1 t/s (23 Nov build: 110.8); M474: repeat noise 0.5 % writing, 1.5 % reading |
| Python | 3.14 (venv) with torch 2.14 + cu130 (carries its own CUDA runtime and cuDNN) | requirements.txt | tests |
| Reasoner | Qwen3.6-35B-A3B UD-Q4_K_M, ctx 32k, split 4.5,3.5 over two GPUs | — | M28 |
| Encoder / re-ranker | Qwen3-Embedding-0.6B / bge-reranker-v2-m3 (GPU 1, ~3.3-6.2 GB) | — | M25, M31 |
| Images | SDXL-Lightning 4 steps, CPU offload, reasoner swapped out (~20 s) | — | M27 |
| HTTPS | Caddy, TLS 1.3 | install.sh | SECURITY.md |
| Voice (TTS) | Piper 1.8.0 (piper-tts, **GPL-3**: its own venv in sys/runtime/piper, run as a separate program, never imported into Aurora's Apache-2.0 code); voices rhasspy/piper-voices @c10ece1 (MIT): it_IT paola (dataset CC0), en_US ljspeech (public domain), CPU | `script/sys_tts_install.sh` | M114: 12.7 s of speech in 0.95 s, 248 MB |
| Natural voice (TTS) | Qwen3-TTS-12Hz-0.6B-Base @5d83992 (Apache-2.0) with qwen-tts 0.1.1, transformers 4.57.3, tokenizers 0.22.1, huggingface_hub 0.36.2, accelerate 1.12.0 in sys/runtime/qwen-tts/pkgs (Aurora's torch 2.14 reused; librosa and torchaudio replaced by script/tts_qwen_shims) | `script/sys_tts_qwen_install.sh` | M122: GPU 0.7 s per second of speech, 3.5 GB; CPU 3.8-4 s per second |
| 3D scenes in the videos | Blender 5.3.0 (official Linux x64 build, hash 02f0899d78e3, GPL: its own program in sys/runtime/blender, run as a separate process, never imported into Aurora's code); optional — without it the flat animation; tarball SHA-256 dacb8264…2e05 pinned from the copy on the first machine, not yet compared with blender.org's published checksum | `script/sys_blender_install.sh`, `install.sh --with-blender` | M465: CPU, 8 threads, 540×960, 8 samples: ~0.2 s per frame, 8.8 s per second of scene with glow and encode |

## Rules learnt the hard way

- The driver comes from Ubuntu, CUDA toolkits from NVIDIA: installing NVIDIA's `cuda` meta-package
  pulls NVIDIA's driver and fights Ubuntu's (the GPUs disappeared in March 2026 after repeated
  580 ↔ 590 switches). `sys_nvidia.sh toolkit` pins NVIDIA's driver packages to -1.
- Blackwell (RTX 50) needs the **open** kernel modules and nvcc ≥ 12.8 to build native kernels.
- The toolkit may be newer than the driver within CUDA 13 (13.4 toolkit on a 13.0 driver: verified);
  a newer *major* needs a newer driver.
- cuDNN from a repository for another Ubuntu release is not needed: torch's wheel carries its own.

## Hardware profiles (sys_profile.py, chosen by install.sh)

| profile | .env values | status |
|---|---|---|
| 2 GPUs ≥ 16 GB | split 4.5,3.5, experts on GPU, ctx 32k, encoder + re-ranker on the second GPU | **measured** (this page) |
| 1 GPU ≥ 24 GB | split 1, 8 MoE layers' experts in RAM, ctx 32k, everything on one GPU | not measured |
| 1 GPU of 16 GB | 28 MoE layers' experts in RAM, ctx 16k, everything on one GPU (48 GB RAM advised) | not measured |
| less, or no NVIDIA GPU | **cloud**: no local reasoner (AURORA_LLM_BACKEND=cloud, no aurora-llm), every step to the chosen provider (Anthropic, OpenAI, Gemini, Mistral, OpenRouter, xAI or Claude Code), always masked, with the owner's exemption (rule 9); encoder + re-ranker on the CPU (bfloat16 where the CPU has it, else float32), 30 candidates at 512 tokens; no dreams, edits or videos; 15 GB of disk | encoder/re-ranker speed **measured** on 4 cores (M151); the whole installation on a clean machine: the Install workflow |

## Endpoint protection (antivirus) — exclusions by path and extension (26 Dec 2026, C1117, M484)

Aurora runs well beside an on-access scanner; it needs no broad exclusion, and none is advised for the system's or the
user's temporary folders. The rule: exclude only what was measured to break or slow Aurora, by path **and** extension,
and only files Aurora makes itself — never what comes from outside (uploads, downloads, harvested papers, plugins'
packages), which should stay scanned.

Measured on Linux with an on-access scanner (fanotify): it holds each file just written and frees it later — 4 s of
30 MB writes and deletes left 8.6 GB (ext4) and 9 GB (tmpfs) not yet freed. Those late frees hide the falls of the free
space that a project cage's disk guard watches (C1117).

| where | what | exclusion | measured |
|---|---|---|---|
| Linux, development machines only | the test suite's invented projects | `/tmp/pytest-of-<user>/` (path, the test files only) | ✅ C1117: 4 of 10 runs failed with another writer on the same disk, 20 of 20 passed quiet |
| Linux, every installation | the projects' folders `<aurora>/usr/<user>/projects/` | **none advised**: the code an AI wrote should stay scanned; the disk guard copes with the scanner since C1117 (falls summed, never offset by late frees) | ✅ 0 of 10 failed with another writer (M486) |

Network shares (the NAS mounts `/mnt/aurora-*`): no exclusion advised either. Since the scanner came, aurora-mount's write probe failed most nights while the backup wrote fine (C1130): the probe now tries again. If it still fails, the narrowest exclusion is the probe's own file name, `.aurora-write-test`, never the share.

Candidates, to measure before advising (not measured):

| where | what | possible narrow exclusion | why it might matter |
|---|---|---|---|
| Linux / Windows | the vector index the harvester rewrites every few seconds | `<aurora>/sys/vault/index/` (Aurora's own index files only) | gigabytes rewritten, scanned at every write |
| Linux / Windows | the local models | `<aurora>/sys/models/**/*.gguf` | tens of GB read at each start of the reasoner; scanned once at download is enough |
| Windows | the plugins' own environments | `C:\Aurora\<install>\.venv\Lib\site-packages\**\*.pyc` | the first listing of the plugins took more than 3 minutes on the test VM (M481), cause not measured |

## Expected to work, not measured

| case | expectation |
|---|---|
| one 24 GB GPU | the reasoner fits on one GPU with the models service on the same card only if VRAM allows; not measured |
| one 16 GB GPU | reasoner with MoE experts on CPU (`AURORA_LLM_CPU_MOE_LAYERS`, M23 measured the transfer cost), slower; not measured end to end |
| Ampere / Ada (RTX 30 / 40) | CUDA 13 supports them; `sys_nvidia.sh llama` builds for the compute capability it finds; not measured |
| no NVIDIA GPU | not supported today |
| other distributions | the scripts use apt and Ubuntu's driver packages: Ubuntu only |
| Windows 10/11 and the Mac (the ports, phase 3) | installed by Aurora_windows/install.ps1 and Aurora_mac/install.sh with the cloud reasoner; Evidentia (an add-on of Linux's root copy) and the bash feature installers (voice, music) are not there and are said so (C1049, C1053); the timelapse's ffmpeg at the idle priority on Windows (C1044); the publications plugin does not start on Windows (C1050, open). Built and platform-tested on this machine; a clean install on the test machines of 21 Dec found these; on 22 Dec the Windows installer ran clean there (health, 9 languages, a cloud answer) and Aurora_windows/uninstall.ps1 removed it (C1056, M476) |
| LAN MQTT printer with a multi-material unit (C1037) | the unit's slots (material, colour, loaded) read with the state, as documented by an independent client; no RFID flag in the answer; a printer without the unit answers «unknown command» and the state has `slots: null`. Tested only against the fake printer, not measured on a real one. Grams used (C1038): only prints Aurora sliced are counted — the print history carries no filament data |
