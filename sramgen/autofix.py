"""Automatic repair of common DRC violations, driven by Magic's own error
boxes. The generator knows the net of every shape, so a violation between
shapes of ONE net (a notch, a thin gap, a narrow neck) can be fixed by
filling it with metal of that net. Violations between two different nets
are never "fixed" here: they mean the router or the placer is wrong.

    fix(asm, gds_writer, cell, workdir) -> report of every round
"""
from . import verify as V
from .rules import snap

LAYER_OF = {"Core local interconnect": "li1", "Metal1": "met1", "Metal2": "met2", "Metal3": "met3", "Metal4": "met4",
            "Local interconnect": "li1"}
SPACE = {"li1": 0.17, "met1": 0.14, "met2": 0.14, "met3": 0.3, "met4": 0.3}
WIDTH = {"li1": 0.17, "met1": 0.14, "met2": 0.14, "met3": 0.3, "met4": 0.3}


def _layer(msg):
    for k, v in LAYER_OF.items():
        if msg.startswith(k):
            return v
    return None


def _nets_near(asm, layer, box, grow):
    x0, y0, x1, y1 = box
    nets = set()
    for L, (a0, b0, a1, b1), net in asm.shapes:
        if L != layer:
            continue
        if a0 - grow <= x1 and x0 <= a1 + grow and b0 - grow <= y1 and y0 <= b1 + grow:
            nets.add(net)
    return nets


def fix_round(asm, boxes):
    """One repair round. Returns (fixed, skipped) lists of (rule, box, action)."""
    fixed, skipped = [], []
    for msg, b in boxes:
        L = _layer(msg)
        if L is None or len(b) != 4 or not any(w in msg for w in ("spacing", "width", "notch", "holes")):
            skipped.append((msg, b, "not a same-net metal rule"))
            continue
        x0, y0, x1, y1 = b
        # the shapes that touch the error box are the two that violate
        nets = _nets_near(asm, L, b, 0.01) - {None}
        if len(nets) != 1:
            skipped.append((msg, b, f"{len(nets)} nets touch it: a real conflict, left alone"))
            continue
        net = nets.pop()
        # fill the box, grown to the layer's minimum width so the patch is legal itself
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        hw, hh = max((x1 - x0) / 2, WIDTH[L] / 2), max((y1 - y0) / 2, WIDTH[L] / 2)
        patch = (snap(cx - hw), snap(cy - hh), snap(cx + hw), snap(cy + hh))
        # the patch must keep its distance from every other net
        if _nets_near(asm, L, patch, SPACE[L] - 0.001) - {None, net}:
            skipped.append((msg, b, "patch would come too close to another net"))
            continue
        asm.rect(L, *patch, net)
        fixed.append((msg, b, f"filled with {net}"))
    return fixed, skipped


def fix(asm, gds, cell, workdir, rounds=3):
    report = []
    for k in range(rounds + 1):
        asm.dw.write_gds(gds)
        d = V.magic_drc(gds, cell, workdir, all_boxes=True)
        report.append(dict(round=k, drc=d["count"], rules=[(m, n) for m, n, _ in d["errors"]]))
        if d["count"] == 0 or k == rounds:
            break
        fixed, skipped = fix_round(asm, d["boxes"])
        report[-1].update(fixed=len(fixed), skipped=len(skipped))
        if not fixed:
            break
    return report
