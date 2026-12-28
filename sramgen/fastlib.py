"""A fast nominal-corner library for big SKY130 simulations in ngspice.

The PDK wraps each transistor in a subcircuit that holds ~180 model bins
*inside* it, because the mismatch terms depend on the instance's W and L.
ngspice then copies every bin for every transistor: 2000 transistors take
130 s and 1.4 GB just to load, and the time grows with the square.

For nominal (no mismatch) runs the mismatch term is zero, so the bins can
live once, at the top level, and the wrapper keeps only its one M line.
Same model equations, same parameters: only the copies are gone.
This module writes that library from the PDK files (nothing is copied out
of the PDK into the course repository: the user's own PDK is processed).
"""
import os
import re

KEEP = ("sky130_fd_pr__nfet_01v8__", "sky130_fd_pr__pfet_01v8__")


def _strip_mismatch(line):
    """Remove '+MC_MM_SWITCH*AGAUSS(...)*(...)' terms (balanced brackets)."""
    out, i = [], 0
    key = "+MC_MM_SWITCH*AGAUSS("
    while True:
        j = line.find(key, i)
        if j < 0:
            out.append(line[i:]); break
        out.append(line[i:j])
        k = j + len("+MC_MM_SWITCH*")
        # AGAUSS(...)
        depth, k2 = 0, k
        while True:
            c = line[k2]
            depth += c == "("; depth -= c == ")"
            k2 += 1
            if depth == 0 and c == ")":
                break
        # *( ... )
        if line[k2:k2 + 2] == "*(":
            depth, k3 = 0, k2 + 1
            while True:
                c = line[k3]
                depth += c == "("; depth -= c == ")"
                k3 += 1
                if depth == 0 and c == ")":
                    break
            k2 = k3
        i = k2
    return "".join(out)


def _process_models(src, dst):
    """Move the model cards out of the wrapper subcircuit."""
    lines = open(src).read().split("\n")
    head, models, sub = [], [], []
    in_sub, in_model = False, False
    for ln in lines:
        low = ln.strip().lower()
        if low.startswith(".subckt"):
            in_sub = True; sub = [ln]; in_model = False
            continue
        if in_sub:
            if low.startswith(".ends"):
                head += sub + [ln]; in_sub = False; in_model = False
                continue
            if low.startswith(".model"):
                in_model = True; models.append(_strip_mismatch(ln)); continue
            if in_model and low.startswith("+"):
                models.append(_strip_mismatch(ln)); continue
            if in_model and (low.startswith("*") or not low):
                continue
            in_model = False
            sub.append(ln)
            continue
        head.append(_strip_mismatch(ln) if "MC_MM_SWITCH" in ln else ln)
    txt = "\n".join(models) + "\n" + "\n".join(head) + "\n"
    if re.search(r"\{[^}]*\b(l|w|mult)\b[^}]*\}", "\n".join(models)):
        raise RuntimeError(f"{src}: a model still depends on the instance size")
    open(dst, "w").write(txt)


def _walk(src, outdir):
    """Copy src into outdir with every include made absolute, processing the
    1.8 V transistor files (recursively)."""
    base = os.path.dirname(src)
    name = os.path.basename(src)
    dst = os.path.join(outdir, name)
    if name.endswith(".pm3.spice") and name.startswith(KEEP):
        _process_models(src, dst)
        return dst
    out = []
    for ln in open(src).read().split("\n"):
        m = re.match(r'\s*\.include\s+"?([^"\s]+)"?', ln, re.I)
        if m:
            p = os.path.normpath(os.path.join(base, m.group(1)))
            if os.path.basename(p).startswith(KEEP):
                p = _walk(p, outdir)
            out.append(f'.include "{p}"')
        else:
            out.append(ln)
    open(dst, "w").write("\n".join(out) + "\n")
    return dst


def build(corner="tt", outdir=None, pdk=None):
    pdk = pdk or os.path.join(os.environ.get("PDK_ROOT", os.path.expanduser("~/pdk")), "sky130A")
    ng = os.path.join(pdk, "libs.tech", "ngspice")
    outdir = os.path.abspath(outdir or os.path.join("out", "fastlib", corner))
    os.makedirs(outdir, exist_ok=True)
    lib = open(os.path.join(ng, "sky130.lib.spice")).read()
    m = re.search(rf"^\.lib {corner}\s*$(.*?)^\.endl", lib, re.M | re.S)
    if not m:
        raise ValueError(corner)
    body = []
    for ln in m.group(1).split("\n"):
        mi = re.match(r'\s*\.include\s+"?([^"\s]+)"?', ln, re.I)
        if mi:
            p = os.path.normpath(os.path.join(ng, mi.group(1)))
            if os.path.basename(p) == f"{corner}.spice":       # the MOSFET corner file
                p = _walk(p, outdir)
            body.append(f'.include "{p}"')
        else:
            body.append(ln)
    top = os.path.join(outdir, f"fast_{corner}.spice")
    open(top, "w").write(f"* fast nominal SKY130 corner {corner} (generated from the PDK)\n" + "\n".join(body) + "\n")
    return top
