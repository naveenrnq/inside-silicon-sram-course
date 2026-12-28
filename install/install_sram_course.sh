#!/bin/bash
# Installs everything the SRAM course uses, on Ubuntu 22.04/24.04 or WSL.
#   bash install_sram_course.sh            (tools in ~/sram_tools, PDK in ~/pdk)
# Magic and Netgen are built from source, because the distro Magic is too old
# for the current sky130A tech file. The PDK comes from the volare release
# assets of open_pdks (Apache 2.0). Nothing proprietary is downloaded.
set -e
PREFIX=${PREFIX:-$HOME/sram_tools}
PDK_ROOT=${PDK_ROOT:-$HOME/pdk}
PDK_HASH=0fe599b2afb6708d281543108caf8310912f54af   # open_pdks build used in the videos
MAGIC_TAG=8.3.520
NETGEN_TAG=1.5.295
SRC=$PREFIX/src
mkdir -p "$PREFIX" "$SRC" "$PDK_ROOT/dl"

echo "== 1/5 system packages"
sudo apt-get update -qq
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq build-essential git python3-venv \
    ngspice xschem yosys tcl-dev tk-dev libx11-dev libcairo2-dev m4 csh zstd curl

echo "== 2/5 Magic $MAGIC_TAG"
[ -d "$SRC/magic" ] || git clone --depth 1 --branch $MAGIC_TAG https://github.com/RTimothyEdwards/magic "$SRC/magic"
(cd "$SRC/magic" && ./configure --prefix="$PREFIX" > configure.log && make -j"$(nproc)" > make.log && make install > install.log)

echo "== 3/5 Netgen $NETGEN_TAG"
[ -d "$SRC/netgen" ] || git clone --depth 1 --branch $NETGEN_TAG https://github.com/RTimothyEdwards/netgen "$SRC/netgen"
(cd "$SRC/netgen" && ./configure --prefix="$PREFIX" > configure.log && make -j"$(nproc)" > make.log && make install > install.log)

echo "== 4/5 SKY130 PDK ($PDK_HASH)"
for a in common sky130_fd_sc_hd sky130_fd_pr; do
  [ -f "$PDK_ROOT/dl/$a.tar.zst" ] || curl -sL -o "$PDK_ROOT/dl/$a.tar.zst" \
     https://github.com/efabless/volare/releases/download/sky130-$PDK_HASH/$a.tar.zst
  tar --zstd -xf "$PDK_ROOT/dl/$a.tar.zst" -C "$PDK_ROOT"
done

echo "== 5/5 Python environment"
python3 -m venv "$PREFIX/venv"
"$PREFIX/venv/bin/pip" install -q gdstk klayout numpy scipy matplotlib pytest networkx cairocffi shapely

cat > "$PREFIX/env.sh" <<ENV
export PATH="$PREFIX/bin:\$PATH"
export PDK_ROOT="$PDK_ROOT"
export PDK=sky130A
source "$PREFIX/venv/bin/activate"
ENV
echo "Done. Run:  source $PREFIX/env.sh && python install/check_env.py"
