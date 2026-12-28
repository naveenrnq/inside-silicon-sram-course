# KLayout batch screenshot: klayout -zz -r kshot.py -rd gds=... -rd png=... [-rd box=x0,y0,x1,y1] [-rd depth=N]
import pya
lv = pya.LayoutView()
lv.load_layout(gds, 0)
lyp = "/home/user/pdk/sky130A/libs.tech/klayout/tech/sky130A.lyp"
try:
    lv.load_layer_props(lyp)
except Exception:
    pass
lv.set_config("background-color", "#0b1730")
lv.set_config("grid-visible", "false")
lv.set_config("text-visible", "false")
lv.max_hier()
try:
    lv.max_hier_levels = int(depth)
except NameError:
    pass
try:
    x0, y0, x1, y1 = [float(v) for v in box.split(",")]
    lv.zoom_box(pya.DBox(x0, y0, x1, y1))
except NameError:
    lv.zoom_fit()
W, H = (1080, 1920) if "portrait" in globals() else (1920, 1080)
lv.save_image(png, W, H)
print("saved", png)
