#!/bin/bash
# Full-chip DRC with KLayout and the SKY130 rule deck (deep, hierarchical mode).
# usage: kdrc.sh layout.gds TOPCELL report.lyrdb [threads]
GDS=$(realpath "$1"); TOP=$2; REP=$(realpath -m "$3"); THR=${4:-4}
DECK=${PDK_ROOT:-$HOME/pdk}/sky130A/libs.tech/klayout/drc/sky130A_mr.drc
xvfb-run -a klayout -b -r "$DECK" -rd input="$GDS" -rd top_cell="$TOP" -rd report="$REP" \
  -rd feol=true -rd beol=true -rd offgrid=true -rd thr="$THR"
