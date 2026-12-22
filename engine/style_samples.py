"""Rebuild the editor swatches from the export renderer."""

from pathlib import Path
from title_overlay import DESIGNS, render

dest = Path(__file__).resolve().parents[1] / "app/public/designs"
dest.mkdir(exist_ok=True, parents=True)
colors = [
    "#5ad15e",
    "#ffcf21",
    "#43e9ff",
    "#ffc429",
    "#ff585a",
    "#aaec57",
    "#ffb737",
    "#f33d42",
    "#e0262c",
    "#d1ff65",
    "#80edff",
    "#ffbf27",
    "#69ebff",
    "#ffcb2f",
    "#ff6bc4",
    "#ffa967",
    "#ff4949",
    "#ec76ff",
    "#ffc544",
    "#ffce21",
    "#ff5e65",
    "#6af5de",
]
for name, accent in zip(DESIGNS, colors, strict=True):
    label = render(
        dict(title="Frogius Gaming", titleStyle=dict(design=name, color=accent))
    )
    label.thumbnail((260, 114))
    label.save(dest / (name + ".png"))
