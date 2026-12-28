# Credits and licences

This course (Inside Silicon, "SRAM Design with Python and Open Tools") and its code use only
openly licensed software and an openly licensed PDK. Every Python script in this repository was
written for the course. No code, GUI, library, documentation or technology file from any
commercial EDA vendor is used, copied or imitated, and no proprietary PDK is used or
distributed.

## Process design kit

| Item | Version used | Licence | Notes |
|---|---|---|---|
| SkyWater SKY130 PDK (sky130A, built by open_pdks) | sky130_fd_pr afc63d29 | Apache 2.0 | Device models, design rules, Magic/KLayout/Netgen tech files. Not redistributed here: install it with open_pdks or volare. The foundry's special SRAM cells are not used: our 6T cell is drawn to the ordinary logic rules. |

## EDA tools

| Tool | Version used | Licence (as shipped) | Used for |
|---|---|---|---|
| Magic VLSI | 8.3.520 | Permissive notice of the Regents of the University of California (BSD style) | DRC, extraction, parasitic extraction |
| Netgen | 1.5.295 | GNU GPL version 1 | LVS |
| ngspice | 42 | BSD 3-Clause (parts CC-BY-SA-4.0 and public domain, per the Debian package) | All circuit simulation |
| Xschem | 3.4.4 | GNU GPL v2 or later | Schematics, netlisting |
| KLayout | 0.28.16 (desktop), 0.30 (Python module) | GNU GPL (v2 or later per the Debian package) | Full-chip DRC, viewing, LEF check |
| Yosys (with ABC) | 0.33 | ISC | Logic synthesis of the bank select decoder, Liberty check |

The tools are run as separate programs. None of their source code is included in this repository.

## Python packages

| Package | Licence |
|---|---|
| gdstk | Boost Software License 1.0 |
| numpy, scipy, networkx, shapely | BSD 3-Clause |
| matplotlib | Matplotlib licence (PSF based) |
| pycairo (video scenes) | LGPL 2.1 or MPL 1.1 |

## Narration

| Item | Licence |
|---|---|
| Kokoro-82M text to speech | Apache 2.0 |
| kNN-VC voice conversion (the presenter's own voice, used with his consent) | MIT |

## Attribution notes

- SKY130: "Copyright 2020 The SkyWater PDK Authors", Apache License 2.0. Anything derived from the
  PDK keeps that notice.
- GPL tools (Netgen, Xschem, KLayout) are used as programs. Our scripts only write their input
  files and read their output, which does not make our code a derivative work. If you
  redistribute the tools themselves, follow their licences.
- OpenRAM (BSD 3-Clause) is a well known open SRAM compiler. This course does not use its code;
  it is mentioned in episode 27 as further reading.

## This repository

The course code licence is chosen by the author before the repository is made public.
The earlier Inside Silicon analog layout series used Apache 2.0.

© 2026 Inside Silicon. All rights reserved for the videos and their scripts.
