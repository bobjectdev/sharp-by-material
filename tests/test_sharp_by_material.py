"""Run with Blender as a Python module: python test_sharp_by_material.py

Works with any bpy version from 4.2 (pip install bpy).
"""
import sys
import tempfile
import time
import unittest
from math import radians
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import sharp_by_material  # noqa: E402


def sharp_count(ob):
    return sum(edge.use_edge_sharp for edge in ob.data.edges)


def material(name, degrees):
    mat = bpy.data.materials.new(name)
    mat.sharp_by_material_angle = radians(degrees)
    return mat


def cylinder(sides=12, *mats):
    bpy.ops.mesh.primitive_cylinder_add(vertices=sides)
    ob = bpy.context.object
    for mat in mats:
        ob.data.materials.append(mat)
    return ob


def select(*obs):
    bpy.ops.object.select_all(action='DESELECT')
    for ob in obs:
        ob.select_set(True)
    bpy.context.view_layer.objects.active = obs[0]


def run():
    return bpy.ops.mesh.sharp_by_material()


class Tests(unittest.TestCase):
    def setUp(self):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        sharp_by_material.register()
        self.settings = bpy.context.scene.sharp_by_material

    def tearDown(self):
        sharp_by_material.unregister()

    def test_limit(self):
        # 12 sides at 30 degrees each, plus 24 cap edges at 90 degrees.
        for limit, expected in ((29, 36), (30, 24), (31, 24), (90, 0), (180, 0), (0, 36)):
            ob = cylinder(12, material("m", limit))
            run()
            self.assertEqual(sharp_count(ob), expected, limit)
            self.assertTrue(all(p.use_smooth for p in ob.data.polygons))

    def test_two_materials_and_borders(self):
        # Sides (30 degrees) and caps (90 degrees) use different materials.
        ob = cylinder(12, material("side", 20), material("cap", 120))
        for p in ob.data.polygons:
            p.material_index = int(abs(p.normal.z) > 0.5)
        run()
        self.assertEqual(sharp_count(ob), 36)  # the lower limit wins on the border
        ob.data.materials[0].sharp_by_material_angle = radians(120)
        run()
        self.assertEqual(sharp_count(ob), 0)
        self.settings.mark_borders = True
        run()
        self.assertEqual(sharp_count(ob), 24)
        ob.data.materials[1] = ob.data.materials[0]  # same material in both slots
        run()
        self.assertEqual(sharp_count(ob), 0)

    def test_uv_borders(self):
        # The default cube is unwrapped as a cross: 5 folds and 7 borders.
        bpy.ops.mesh.primitive_cube_add()
        ob = bpy.context.object
        ob.data.materials.append(material("m", 180))
        ob.data.edges[0].use_seam = True
        run()
        self.assertEqual(sharp_count(ob), 0)
        self.settings.mark_uv_borders = True
        run()
        self.assertEqual(sharp_count(ob), 7)
        # Same result in Edit Mode.
        bpy.ops.object.mode_set(mode='EDIT')
        run()
        bpy.ops.object.mode_set(mode='OBJECT')
        self.assertEqual(sharp_count(ob), 7)
        for uv in ob.data.uv_layers.active.uv:
            uv.vector = (0, 0)
        run()
        self.assertEqual(sharp_count(ob), 0)
        ob.data.uv_layers.remove(ob.data.uv_layers.active)
        run()
        self.assertEqual(sharp_count(ob), 0)

    def test_uv_borders_open_grid(self):
        bpy.ops.mesh.primitive_grid_add(x_subdivisions=4, y_subdivisions=4)
        self.settings.mark_uv_borders = True
        run()
        self.assertEqual(sharp_count(bpy.context.object), 0)

    def test_two_objects_two_angles(self):
        a, b = cylinder(12, material("a", 20)), cylinder(12, material("b", 60))
        select(a, b)
        run()
        self.assertEqual((sharp_count(a), sharp_count(b)), (36, 24))

    def test_keep_existing(self):
        ob = cylinder(12, material("m", 100))
        ob.data.edges[0].use_edge_sharp = True
        self.settings.keep_existing = True
        run()
        self.assertEqual(sharp_count(ob), 1)
        self.settings.keep_existing = False
        run()
        self.assertEqual(sharp_count(ob), 0)

    def test_no_material_and_bad_index(self):
        ob = cylinder(12)
        self.settings.no_material_angle = radians(20)
        run()
        self.assertEqual(sharp_count(ob), 36)
        ob.data.materials.append(material("m", 60))
        for p in ob.data.polygons:
            p.material_index = 7
        run()
        self.assertEqual(sharp_count(ob), 24)
        ob.data.materials[0] = None
        run()
        self.assertEqual(sharp_count(ob), 36)

    def test_object_linked_slot(self):
        ob = cylinder(12, material("data", 100))
        ob.material_slots[0].link = 'OBJECT'
        ob.material_slots[0].material = material("object", 20)
        run()
        self.assertEqual(sharp_count(ob), 36)

    def test_edit_mode(self):
        a, b = cylinder(12, material("a", 20)), cylinder(12, material("b", 60))
        select(a, b)
        bpy.ops.object.mode_set(mode='EDIT')
        run()
        self.assertEqual(bpy.context.mode, 'EDIT_MESH')
        bpy.ops.object.mode_set(mode='OBJECT')
        self.assertEqual((sharp_count(a), sharp_count(b)), (36, 24))
        self.assertTrue(all(p.use_smooth for p in a.data.polygons))

    def test_odd_meshes(self):
        mesh = bpy.data.meshes.new("fan")  # three faces on one edge, open borders
        mesh.from_pydata([(0, 0, 0), (0, 0, 1), (1, 0, 0), (-1, 0, 0), (0, 1, 0)],
                         [(2, 3)], [(0, 1, 2), (0, 1, 3), (0, 1, 4)])
        fan = bpy.data.objects.new("fan", mesh)
        empty = bpy.data.objects.new("empty", bpy.data.meshes.new("empty"))
        for ob in (fan, empty):
            bpy.context.collection.objects.link(ob)
        for name in "ab":
            mesh.materials.append(material(name, 30))
        select(fan, empty)
        self.settings.mark_borders = True
        run()
        self.assertEqual(sharp_count(fan), 0)
        mesh.polygons[1].material_index = 1
        run()
        self.assertEqual(sharp_count(fan), 1)

    def test_nothing_selected(self):
        self.assertFalse(bpy.ops.mesh.sharp_by_material.poll())

    def test_linked_mesh_is_skipped(self):
        with tempfile.TemporaryDirectory() as folder:
            path = str(Path(folder) / "lib.blend")
            cylinder(12, material("m", 20)).name = "Lib"
            bpy.ops.wm.save_as_mainfile(filepath=path)
            bpy.ops.wm.read_factory_settings(use_empty=True)
            with bpy.data.libraries.load(path, link=True) as (_, to):
                to.objects = ["Lib"]
            linked = to.objects[0]
            bpy.context.collection.objects.link(linked)
            local = cylinder(12, linked.data.materials[0])
            select(local, linked)
            run()
            # The angle is saved in the file and comes with the linked material.
            self.assertEqual((sharp_count(local), sharp_count(linked)), (36, 0))

    def test_shading_conflicts_are_named(self):
        ob = cylinder(12, material("m", 20))
        self.assertEqual(sharp_by_material.shading_conflict(ob), "")
        if bpy.ops.object.shade_auto_smooth() != {'FINISHED'}:
            # Before 5.0, the asset is not loaded yet in background mode.
            path = Path(bpy.utils.system_resource('DATAFILES')) / "assets/geometry_nodes"
            with bpy.data.libraries.load(str(path / "smooth_by_angle.blend")) as (src, to):
                to.node_groups = src.node_groups
            ob.modifiers.new("Smooth", 'NODES').node_group = to.node_groups[0]
        self.assertIn("Smooth by Angle", sharp_by_material.shading_conflict(ob))
        ob.modifiers.clear()
        ob.data.normals_split_custom_set([(0, 0, 1)] * len(ob.data.loops))
        self.assertEqual(sharp_by_material.shading_conflict(ob), "custom normals")

    def test_undo_is_one_step(self):
        a, b = cylinder(12, material("a", 20)), cylinder(12, material("b", 60))
        a.name, b.name = "a", "b"
        select(a, b)
        bpy.ops.ed.undo_push(message="before")
        bpy.ops.mesh.sharp_by_material('EXEC_DEFAULT', True)
        self.assertEqual(sharp_count(bpy.data.objects["a"]), 36)
        bpy.ops.ed.undo()
        self.assertEqual([sharp_count(bpy.data.objects[n]) for n in "ab"], [0, 0])

    def test_large_mesh(self):
        bpy.ops.mesh.primitive_grid_add(x_subdivisions=1000, y_subdivisions=1000)
        self.settings.mark_borders = self.settings.mark_uv_borders = True
        start = time.perf_counter()
        run()
        print(f"1M faces: {time.perf_counter() - start:.2f} s")


if __name__ == "__main__":
    print("Blender", bpy.app.version_string)
    unittest.main()
