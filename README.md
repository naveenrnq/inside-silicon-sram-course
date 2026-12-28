# SRAM Design with Python and Open Tools (SKY130)

Course code for the Inside Silicon video series that builds an SRAM from a single 6T bitcell up to a
1 Mb memory, DRC and LVS clean, with read and write checks and post-layout analysis.

Everything here is original Python and shell written for the course. It drives only openly licensed
tools (Magic, Netgen, ngspice, Xschem, KLayout, Yosys) on the openly licensed SkyWater SKY130 PDK.
No commercial EDA software, library, documentation or PDK is used, copied or distributed.

## Layout of the repository

| Folder | What it holds |
|---|---|
| `install/` | `install_sram_course.sh` sets up the tools and the PDK on Ubuntu 22.04/24.04 or WSL; `check_env.py` checks them |
| `sramgen/` | The SRAM generator library: rules, bitcell, array, periphery, decoder, bank, chip, netlists, simulation and verification |
| `flows/` | One script per episode step (`eNN_*.py`), run in episode order |
| `schem/` | Xschem schematics used in the videos |
| `tests/` | Checks |

## Quick start

```bash
bash install/install_sram_course.sh
python3 install/check_env.py
```

Then follow the episodes: each video names the `flows/` script it runs.

## Credits and licences

See [CREDITS_AND_LICENSES.md](CREDITS_AND_LICENSES.md) for every tool, the PDK and the Python packages
used, with their licences and attribution notes.

The licence for this course code will be added before the repository is made public.

© 2026 Inside Silicon
