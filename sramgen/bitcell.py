"""The 6T SRAM bitcell, drawn with the normal SKY130 logic rules.

Why not the foundry's dense SRAM cell? SkyWater's own SRAM cells use
special, smaller rules that are only allowed inside their own IP. This
course draws its own cell to the standard periphery rules, so every
check below is the ordinary rule deck. The price is area (~8 um^2).

Topology (one horizontal NMOS strip, one horizontal PMOS strip):

      x:  BL  |PG_L|  Q  |PD_L|  GND  |PD_R|  QB  |PG_R|  BLB
    NMOS: [==][####][==][####][=====][####][==][####][==]   y ~ 1.05
                         gate=QB        gate=Q
    PMOS:            [==][####][=====][####][==]            y ~ 2.67
                      Q   PU_L   VDD   PU_R  QB

  * PD_L and PU_L share one vertical poly (gate QB); PD_R and PU_R share
    the other (gate Q). That is the two cross-coupled inverters.
  * The two pass gates PG_L / PG_R hang down into a horizontal poly
    word line at the bottom of the cell.
  * Q and QB are vertical li1 strips joining the NMOS and PMOS
    drains; two short li1 bars in the N-P gap make the cross coupling.
  * met1 (vertical): bit lines BL and BLB.
    met2 (horizontal): WL strap, GND rail, VDD rail.
  * Rows are mirrored about the top edge, so two rows share one nwell
    and their VDD rails sit next to each other.

All numbers come from sramgen.rules; Magic DRC checks the result.
"""
from dataclasses import dataclass

from . import rules as R
from .rules import snap
from .geom import Drawing, via


GRID = 0.215   # routing grid of the generator (see cellgen.GX)


def _grid_up(v):
    import math
    return snap(math.ceil(round(v / GRID, 6)) * GRID)


@dataclass
class BitcellSize:
    """Transistor sizes in um. Cell ratio = (Wpd/Lpd)/(Wpg/Lpg)."""
    wn: float = 0.55     # NMOS strip width (pass gate and pull down)
    l_pg: float = 0.25   # pass gate length (longer = weaker access)
    l_pd: float = 0.15   # pull down length
    wp: float = 0.42     # PMOS width (pull up)
    l_pu: float = 0.15   # pull up length (must equal l_pd: shared poly)

    @property
    def cell_ratio(self):
        return (self.wn / self.l_pd) / (self.wn / self.l_pg)

    @property
    def pullup_ratio(self):
        return (self.wp / self.l_pu) / (self.wn / self.l_pg)


# Fixed geometry choices (explained in episode 9)
CENTER = 0.395    # GND / VDD column between the two inverter gates
SHIFT = 0.125     # gate contacts shift toward the centre (clears Q/QB li)
LI_PAD_H = R.LICON + 2 * R.LI_ENC_LICON_1D   # 0.33: li pad on a contact


def bitcell(sz=None, name="sram6t"):
    """Draw the bitcell. Returns (Drawing, info dict)."""
    sz = sz or BitcellSize()
    assert sz.l_pu == sz.l_pd, "PD and PU share one poly line"
    dw = Drawing(name)
    lic = R.LICON
    h = lic / 2

    # ---- x positions (left diffusion edge at x = DIFF_S/2) ---------
    x = snap(R.DIFF_S / 2)
    xd0 = x
    x_bl = snap(x + R.DIFF_ENC_LICON + h)
    x += R.SD_OUTER
    pg_l = (snap(x), snap(x + sz.l_pg)); x += sz.l_pg
    x_q = snap(x + R.SD_INNER / 2); x += R.SD_INNER
    g_l = (snap(x), snap(x + sz.l_pd)); x += sz.l_pd
    x_c = snap(x + CENTER / 2); x += CENTER
    g_r = (snap(x), snap(x + sz.l_pd)); x += sz.l_pd
    x_qb = snap(x + R.SD_INNER / 2); x += R.SD_INNER
    pg_r = (snap(x), snap(x + sz.l_pg)); x += sz.l_pg
    x_blb = snap(x + R.LICON_GATE_S + h)
    x += R.SD_OUTER
    xd1 = snap(x)
    # pad the cell to the 0.215 um routing grid so periphery cells and the
    # block router line up with every column (track alignment)
    W = _grid_up(snap(xd1 + R.DIFF_S / 2))
    xc_l = snap((g_l[0] + g_l[1]) / 2)
    xc_r = snap((g_r[0] + g_r[1]) / 2)

    # ---- y positions ------------------------------------------------
    wl_pad = lic + 2 * R.POLY_ENC_LICON_1D          # 0.33 tall poly row
    y_wl0 = snap(R.POLY_S / 2)                      # mirror neighbour 0.21
    y_wl1 = snap(y_wl0 + wl_pad)
    y_wl = snap((y_wl0 + y_wl1) / 2)
    y_n0 = snap(y_wl1 + R.POLY_S + R.POLY_ENDCAP)   # PD poly ends 0.21 above WL
    y_n1 = snap(y_n0 + sz.wn)
    y_gnd = snap((y_n0 + y_n1) / 2)
    y_c1 = snap(y_n1 + R.PLICON_DIFF_S + h)         # Q gate contact
    y_c2 = snap(y_c1 + wl_pad + R.POLY_S)           # QB gate contact
    y_p0 = snap(y_c2 + h + R.PLICON_PSDM_S + R.SDM_ENC_DIFF)
    y_p1 = snap(y_p0 + sz.wp)
    y_vdd = snap((y_p0 + y_p1) / 2)
    H = _grid_up(snap(y_p1 + R.POLY_ENDCAP + R.POLY_S / 2))

    # ---- diffusion + implants + well --------------------------------
    dw.rect("diff", xd0, y_n0, xd1, y_n1)
    xp0 = snap(g_l[0] - R.SD_OUTER)
    xp1 = snap(g_r[1] + R.SD_OUTER)
    dw.rect("diff", xp0, y_p0, xp1, y_p1)
    dw.rect("nsdm", 0, snap(y_n0 - R.SDM_ENC_DIFF), W, snap(y_n1 + R.SDM_ENC_DIFF))
    dw.rect("psdm", 0, snap(y_p0 - R.SDM_ENC_DIFF), W, H)
    dw.rect("nwell", 0, snap(y_p0 - R.NWELL_ENC_PDIFF), W, H)

    # ---- poly -------------------------------------------------------
    dw.rect("poly", 0, y_wl0, W, y_wl1, "WL")                  # word line
    top_pg = snap(y_n1 + R.POLY_ENDCAP)
    dw.rect("poly", pg_l[0], y_wl1 - 0.01, pg_l[1], top_pg, "WL")
    dw.rect("poly", pg_r[0], y_wl1 - 0.01, pg_r[1], top_pg, "WL")
    bot = snap(y_n0 - R.POLY_ENDCAP)
    topg = snap(y_p1 + R.POLY_ENDCAP)
    dw.rect("poly", g_l[0], bot, g_l[1], topg, "QB")
    dw.rect("poly", g_r[0], bot, g_r[1], topg, "Q")

    # gate contacts in the N-P gap (shifted toward the centre column)
    xl_c = snap(xc_l + SHIFT)   # QB gate contact (upper)
    xr_c = snap(xc_r - SHIFT)   # Q gate contact (lower)
    pe, pe1 = R.POLY_ENC_LICON, R.POLY_ENC_LICON_1D
    dw.rect("poly", xl_c - h - pe, y_c2 - h - pe1, xl_c + h + pe, y_c2 + h + pe1, "QB")
    dw.rect("poly", xr_c - h - pe, y_c1 - h - pe1, xr_c + h + pe, y_c1 + h + pe1, "Q")
    dw.rect("licon1", xl_c - h, y_c2 - h, xl_c + h, y_c2 + h, "QB")
    dw.rect("licon1", xr_c - h, y_c1 - h, xr_c + h, y_c1 + h, "Q")
    npc = R.NPC_ENC_PLICON
    dw.rect("npc", xl_c - h - npc if xl_c < xr_c else xr_c - h - npc,
            y_c1 - h - npc, max(xl_c, xr_c) + h + npc, y_c2 + h + npc)
    # word line contact (centre column), NPC runs to the mirror edge
    dw.rect("licon1", x_c - h, y_wl - h, x_c + h, y_wl + h, "WL")
    dw.rect("npc", x_c - h - npc, 0, x_c + h + npc, y_wl + h + npc)

    # ---- diffusion contacts + li1 ------------------------------------
    def dcon(xx, yy, net, li=True):
        dw.rect("licon1", xx - h, yy - h, xx + h, yy + h, net)
        if li:
            dw.rect("li1", xx - h, yy - LI_PAD_H / 2, xx + h, yy + LI_PAD_H / 2, net)

    dcon(x_bl, y_gnd, "BL")
    dcon(x_blb, y_gnd, "BLB")
    dcon(x_c, y_gnd, "GND")
    dcon(x_c, y_vdd, "VDD")
    dcon(x_q, y_gnd, "Q", li=False)
    dcon(x_q, y_vdd, "Q", li=False)
    dcon(x_qb, y_gnd, "QB", li=False)
    dcon(x_qb, y_vdd, "QB", li=False)
    e = R.LI_ENC_LICON_1D
    # vertical Q / QB strips joining the NMOS and PMOS drains
    dw.rect("li1", x_q - h, y_gnd - h - e, x_q + h, y_vdd + h + e, "Q")
    dw.rect("li1", x_qb - h, y_gnd - h - e, x_qb + h, y_vdd + h + e, "QB")
    # cross coupling bars: Q -> gate of right inverter, QB -> left
    dw.rect("li1", x_q - h, y_c1 - h, xr_c + h, y_c1 + h, "Q")
    dw.rect("li1", xr_c - h, y_c1 - LI_PAD_H / 2, xr_c + h, y_c1 + LI_PAD_H / 2, "Q")
    dw.rect("li1", xl_c - h, y_c2 - h, x_qb + h, y_c2 + h, "QB")
    dw.rect("li1", xl_c - h, y_c2 - LI_PAD_H / 2, xl_c + h, y_c2 + LI_PAD_H / 2, "QB")
    # word line contact li pad
    dw.rect("li1", x_c - h, y_wl - LI_PAD_H / 2, x_c + h, y_wl + LI_PAD_H / 2, "WL")

    # ---- metal: bit lines (met1 vertical), rails (met2 horizontal) ---
    bw = snap(R.MCON / 2 + R.M1_ENC_MCON)   # half width of a bit line
    dw.rect("met1", x_bl - bw, 0, x_bl + bw, H, "BL")
    dw.rect("met1", x_blb - bw, 0, x_blb + bw, H, "BLB")
    dw.rect("mcon", x_bl - h, y_gnd - h, x_bl + h, y_gnd + h, "BL")
    dw.rect("mcon", x_blb - h, y_gnd - h, x_blb + h, y_gnd + h, "BLB")
    rail = snap(R.VIA / 2 + R.M2_ENC_VIA)   # 0.13: half height of a rail
    for net, yy in (("WL", y_wl), ("GND", y_gnd), ("VDD", y_vdd)):
        via(dw, "mcon", x_c, yy, net, lower=False)
        via(dw, "via", x_c, yy, net, upper=False)
        dw.rect("met2", 0, yy - rail, W, yy + rail, net)

    # ---- pins + boundary --------------------------------------------
    dw.label("met1", x_bl, snap(H / 2), "BL")
    dw.label("met1", x_blb, snap(H / 2), "BLB")
    for net, yy in (("WL", y_wl), ("GND", y_gnd), ("VDD", y_vdd)):
        dw.label("met2", snap(W / 2), yy, net)
    # body terminals: the nwell is the PMOS body (VPB); the p-substrate
    # is the NMOS body, which Magic always calls VSUBS. Both reach a tap
    # only in the array, through the strap cells.
    dw.label("nwell", snap(W / 2), snap(H - 0.1), "VPB")
    lay, dt = (235, 4)
    import gdstk
    dw.cell.add(gdstk.rectangle((0, 0), (W, H), layer=lay, datatype=dt))

    info = dict(W=W, H=H, area=round(W * H, 4), x_bl=x_bl, x_blb=x_blb,
                x_c=x_c, y_wl=y_wl, y_gnd=y_gnd, y_vdd=y_vdd,
                x_q=x_q, x_qb=x_qb, sizes=sz,
                cell_ratio=round(sz.cell_ratio, 3),
                pullup_ratio=round(sz.pullup_ratio, 3))
    return dw, info


def bitcell_spice(sz=None, name="sram6t"):
    """Reference (schematic) netlist of the bitcell for LVS and simulation."""
    sz = sz or BitcellSize()
    n = "sky130_fd_pr__nfet_01v8"
    p = "sky130_fd_pr__pfet_01v8"
    return f"""* 6T SRAM bitcell, sizes in um
.subckt {name} BL BLB WL VDD GND VPB VSUBS
XPGL BL WL Q VSUBS {n} w={sz.wn} l={sz.l_pg}
XPDL Q QB GND VSUBS {n} w={sz.wn} l={sz.l_pd}
XPUL Q QB VDD VPB {p} w={sz.wp} l={sz.l_pu}
XPDR QB Q GND VSUBS {n} w={sz.wn} l={sz.l_pd}
XPUR QB Q VDD VPB {p} w={sz.wp} l={sz.l_pu}
XPGR BLB WL QB VSUBS {n} w={sz.wn} l={sz.l_pg}
.ends {name}
"""


TAP_W = 0.41   # tap width: licon 0.17 + licon.7 0.12 each side


def strap(info, name="sram_strap"):
    """Well-tap column cell, same height as the bitcell.

    Holds a P+ tap (substrate -> GND) at the NMOS level and an N+ tap
    (nwell -> VDD) at the PMOS level. The word line poly and the three
    met2 rails run straight through. Place one every N columns so no
    transistor is further than the latch-up limit (15 um) from a tap.
    """
    dw = Drawing(name)
    H = info["H"]
    sz = info["sizes"]
    W = _grid_up(TAP_W + R.DIFF_S)
    h = R.LICON / 2
    x0, x1 = snap(R.DIFF_S / 2), snap(W - R.DIFF_S / 2)
    xc = snap(W / 2)
    y_n0 = snap(info["y_gnd"] - sz.wn / 2)
    y_n1 = snap(info["y_gnd"] + sz.wn / 2)
    y_p0 = snap(info["y_vdd"] - sz.wp / 2)
    y_p1 = snap(info["y_vdd"] + sz.wp / 2)
    dw.rect("tap", x0, y_n0, x1, y_n1, "GND")
    dw.rect("psdm", 0, snap(y_n0 - R.SDM_ENC_DIFF), W, snap(y_n1 + R.SDM_ENC_DIFF))
    dw.rect("tap", x0, y_p0, x1, y_p1, "VDD")
    dw.rect("nsdm", 0, snap(y_p0 - R.SDM_ENC_DIFF), W, H)
    dw.rect("nwell", -0.05, snap(y_p0 - R.NWELL_ENC_PDIFF), W + 0.05, H)  # 0.18 around the tap, also at array edges
    # word line poly row runs through
    wl_pad = R.LICON + 2 * R.POLY_ENC_LICON_1D
    dw.rect("poly", 0, snap(info["y_wl"] - wl_pad / 2), W,
            snap(info["y_wl"] + wl_pad / 2), "WL")
    rail = snap(R.VIA / 2 + R.M2_ENC_VIA)
    for net, yy in (("GND", info["y_gnd"]), ("VDD", info["y_vdd"])):
        dw.rect("licon1", xc - h, yy - h, xc + h, yy + h, net)
        dw.rect("li1", xc - h, yy - LI_PAD_H / 2, xc + h, yy + LI_PAD_H / 2, net)
        via(dw, "mcon", xc, yy, net, lower=False)
        via(dw, "via", xc, yy, net, upper=False)
    for net, yy in (("WL", info["y_wl"]), ("GND", info["y_gnd"]), ("VDD", info["y_vdd"])):
        dw.rect("met2", 0, yy - rail, W, yy + rail, net)
    # vertical met3 power straps over the tap column (a local power grid):
    # VDD at x = 0.2, GND at x = 0.86, via2 down to the met2 rails
    for net, xs, yy in (("VDD", 0.2, info["y_vdd"]), ("GND", 0.86, info["y_gnd"])):
        dw.rect("met3", xs - 0.15, 0, xs + 0.15, H, net)
        dw.rect("met2", xs - 0.185, yy - 0.185, xs + 0.185, yy + 0.185, net)
        dw.rect("via2", xs - 0.1, yy - 0.1, xs + 0.1, yy + 0.1, net)
        dw.rect("met3", xs - 0.165, yy - 0.165, xs + 0.165, yy + 0.165, net)
    import gdstk
    dw.cell.add(gdstk.rectangle((0, 0), (W, H), layer=235, datatype=4))
    return dw, dict(W=W, H=H, x_vdd=0.2, x_gnd=0.86)
