"""Save a picture of a GDS file the way KLayout shows it, with the SKY130 layer colours, no window needed.

    python install/klayout_shot.py file.gds out.png [width height]
"""
import os, sys
import klayout.lay as lay

gds, png = sys.argv[1], sys.argv[2]
w, h = (int(sys.argv[3]), int(sys.argv[4])) if len(sys.argv) > 4 else (1600, 900)
lyp = os.path.join(os.environ.get("PDK_ROOT", os.path.expanduser("~/pdk")), "sky130A/libs.tech/klayout/tech/sky130A.lyp")
v = lay.LayoutView()
v.load_layout(gds)
v.load_layer_props(lyp)
v.max_hier()
v.zoom_fit()
v.set_config("background-color", "#08101e")
v.save_image(png, w, h)
print("saved", png)
