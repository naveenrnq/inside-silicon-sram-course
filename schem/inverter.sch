v {xschem version=3.4.4 file_version=1.2}
G {}
K {}
V {}
S {}
E {}
N 300 -320 300 -260 {lab=Y}
N 300 -290 380 -290 {lab=Y}
N 240 -350 240 -230 {lab=A}
N 180 -290 240 -290 {lab=A}
N 240 -350 260 -350 {lab=A}
N 240 -230 260 -230 {lab=A}
N 300 -440 300 -380 {lab=VDD}
N 300 -350 340 -350 {lab=VDD}
N 340 -380 340 -350 {lab=VDD}
N 300 -380 340 -380 {lab=VDD}
N 300 -200 300 -140 {lab=GND}
N 300 -230 340 -230 {lab=GND}
N 340 -230 340 -200 {lab=GND}
N 300 -200 340 -200 {lab=GND}
C {devices/ipin.sym} 180 -290 0 0 {name=p1 lab=A}
C {devices/opin.sym} 380 -290 0 0 {name=p2 lab=Y}
C {devices/iopin.sym} 300 -440 3 0 {name=p3 lab=VDD}
C {devices/iopin.sym} 300 -140 1 0 {name=p4 lab=GND}
C {sky130_fd_pr/pfet_01v8.sym} 280 -350 0 0 {name=MP
L=0.15
W=0.84
nf=1 mult=1
model=pfet_01v8
spiceprefix=X
}
C {sky130_fd_pr/nfet_01v8.sym} 280 -230 0 0 {name=MN
L=0.15
W=0.42
nf=1 mult=1
model=nfet_01v8
spiceprefix=X
}
