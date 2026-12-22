# Sharp by Material

A Blender add-on that marks sharp edges with a different angle for each material.

One angle for a whole asset rarely works: rubber should stay smooth where machined metal needs crisp edges. Give each material its own angle, then mark every selected object in one click.

![The same torch twice, before and after](images/before-after.png)

*Left: 30° everywhere, so the rubber gets hard ridges and the cut steel loses its facets. Right: one angle per material.*

## Features

- Lists every material of the selected objects, with an angle next to each one. The angle is saved in the material.
- Marks an edge as sharp when its angle is above the limit of its material. Between two materials, the lower limit wins.
- **Mark Material Borders** also marks every edge between two different materials.
- **Mark UV Borders** also marks every edge where the active UV map is split, which helps before baking a normal map.
- **Keep Existing Sharp Edges** only adds sharp edges. When it is off, edges under the limit are cleared, including the ones you marked by hand.
- Works on many objects at once, in Object Mode and Edit Mode. One undo reverts everything.

## Install

Blender 4.2 or later. Download the `.zip` from the releases page and drag it into the Blender window.

## Use

1. Select your objects and open the sidebar of the 3D View (`N`), tab **Sharp**.
2. Set the angle of each material.
3. Click **Mark Sharp Edges**. Click again after changing an angle, the mesh or its UVs.

![The Sharp panel, with an angle next to each material](images/panel.png)

In Edit Mode, the marked edges are drawn in light blue:

![The marked edges in Edit Mode](images/sharp-edges.png)

## Good to know

- Faces are set to smooth shading, because sharp edges are not visible on flat faces. You can turn this off.
- Custom normals (common after an FBX import) and the Smooth by Angle modifier can hide the result. The add-on warns you when it finds one.
- UV borders come from the real splits of the UV map. An edge only marked as a seam does not count until you unwrap.
- Linked meshes cannot be edited, so they are skipped.

## Build and test

```
blender --command extension build --source-dir sharp_by_material
pip install bpy
python tests/test_sharp_by_material.py
```

The `.zip` of each release is built from this repository by the [Release workflow](.github/workflows/release.yml).

## License

GPL-3.0-or-later. Copyright 2026 Bobjectdev.
