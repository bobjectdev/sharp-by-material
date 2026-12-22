# SPDX-FileCopyrightText: 2026 Bobjectdev
# SPDX-License-Identifier: GPL-3.0-or-later
"""Mark sharp edges with a different angle for each material."""

from math import pi, radians

import bmesh
import bpy
import numpy as np
from bpy.props import BoolProperty, FloatProperty, PointerProperty

DEFAULT_ANGLE = radians(30.0)

# Face normals are stored in single precision. Without this margin, a 12-sided
# cylinder at a 30 degree limit would get sharp edges on some sides only.
ANGLE_MARGIN = radians(0.02)

# Closer than this, two UV points are the same one. Blender uses the same value.
UV_MARGIN = 0.0001


def selected_meshes(context):
    """Return one object per mesh, so that instances are handled once."""
    if context.mode == 'EDIT_MESH':
        objects = context.objects_in_mode
    else:
        objects = context.selected_objects
    by_mesh = {}
    for ob in objects:
        if ob.type == 'MESH':
            by_mesh.setdefault(ob.data, ob)
    return list(by_mesh.values())


def materials_of(objects):
    """Return the materials used by the objects, and whether a slot is empty."""
    materials = {}
    has_empty = False
    for ob in objects:
        if not ob.material_slots:
            has_empty = True
        for slot in ob.material_slots:
            if slot.material:
                materials[slot.material] = None
            else:
                has_empty = True
    return sorted(materials, key=lambda mat: mat.name.lower()), has_empty


def read(collection, attribute, dtype, width=1):
    values = np.empty(len(collection) * width, dtype=dtype)
    collection.foreach_get(attribute, values)
    return values.reshape(-1, width) if width > 1 else values


def face_materials(ob, no_material_angle):
    """Return a material number and an angle limit for each face."""
    slots = [slot.material for slot in ob.material_slots] or [None]
    # Two slots can hold the same material: there is no border between them.
    numbers = {mat: i for i, mat in enumerate(dict.fromkeys(slots))}
    slot_number = np.array([numbers[mat] for mat in slots])
    slot_limit = np.array([
        mat.sharp_by_material_angle if mat else no_material_angle for mat in slots
    ])
    # Like Blender, use the last slot when a face points past the end.
    index = read(ob.data.polygons, "material_index", np.int32)
    index = np.clip(index, 0, len(slots) - 1)
    return slot_number[index], slot_limit[index]


def read_uvs(mesh):
    """Return the active UV of each face corner."""
    if not mesh.is_editmode:
        return read(mesh.uv_layers.active.uv, "vector", np.float32, 2)
    # In Edit Mode, the mesh gives no access to its UVs.
    bm = bmesh.from_edit_mesh(mesh)
    layer = bm.loops.layers.uv.active
    return np.array(
        [loop[layer].uv[:] for face in bm.faces for loop in face.loops], dtype=np.float32)


def corner_uvs(mesh, corner_vertex):
    """Return the UVs of both ends of each corner's edge, in a fixed vertex order."""
    uv = read_uvs(mesh)
    following = np.arange(len(mesh.loops)) + 1
    start = read(mesh.polygons, "loop_start", np.int32)
    total = read(mesh.polygons, "loop_total", np.int32)
    following[start + total - 1] = start
    # Two faces usually go along their shared edge in opposite directions.
    swap = (corner_vertex > corner_vertex[following])[:, None]
    here, there = uv, uv[following]
    return np.hstack((np.where(swap, there, here), np.where(swap, here, there)))


def compute_sharp(ob, settings):
    """Return the new sharp state of each edge of the object's mesh."""
    mesh = ob.data
    sharp = read(mesh.edges, "use_edge_sharp", bool)
    if not mesh.polygons:
        return sharp

    number, limit = face_materials(ob, settings.no_material_angle)
    normal = read(mesh.polygons, "normal", np.float32, 3).astype(np.float64)

    # Group the face corners by edge, to find the faces around each edge.
    corner_edge = read(mesh.loops, "edge_index", np.int32)
    corner_face = np.repeat(
        np.arange(len(mesh.polygons)), read(mesh.polygons, "loop_total", np.int32))
    order = np.argsort(corner_edge, kind='stable')
    face = corner_face[order]
    count = np.bincount(corner_edge, minlength=len(mesh.edges))
    start = np.cumsum(count) - count

    # The angle only makes sense between exactly two faces. Other edges, such as
    # open borders, keep their current state.
    pair = np.flatnonzero(count == 2)
    a, b = face[start[pair]], face[start[pair] + 1]
    half_chord = np.linalg.norm(normal[a] - normal[b], axis=1) / 2.0
    angle = 2.0 * np.arcsin(np.clip(half_chord, 0.0, 1.0))
    # Between two materials, the lower limit wins.
    over = angle > np.minimum(limit[a], limit[b]) + ANGLE_MARGIN
    sharp[pair] = over | sharp[pair] if settings.keep_existing else over

    used = np.flatnonzero(count)

    def mark_where_faces_differ(values, margin):
        """Mark the edges whose faces do not all have the same values."""
        first = np.repeat(values[start[used]], count[used], axis=0)
        differs = (np.abs(values - first) > margin).any(axis=1)
        sharp[used[np.logical_or.reduceat(differs, start[used])]] = True

    if settings.mark_borders:
        mark_where_faces_differ(number[face][:, None], 0)
    if settings.mark_uv_borders and mesh.uv_layers.active:
        corner_vertex = read(mesh.loops, "vertex_index", np.int32)
        mark_where_faces_differ(corner_uvs(mesh, corner_vertex)[order], UV_MARGIN)
    return sharp


def write_sharp(mesh, sharp, shade_smooth):
    if mesh.is_editmode:
        bm = bmesh.from_edit_mesh(mesh)
        for edge, value in zip(bm.edges, sharp.tolist()):
            edge.smooth = not value
        if shade_smooth:
            for face in bm.faces:
                face.smooth = True
        bmesh.update_edit_mesh(mesh, loop_triangles=False, destructive=False)
        return
    mesh.edges.foreach_set("use_edge_sharp", sharp)
    if shade_smooth:
        mesh.polygons.foreach_set("use_smooth", np.ones(len(mesh.polygons), dtype=bool))
    mesh.update()


def shading_conflict(ob):
    """Name what would hide the result on this object, if anything."""
    if ob.data.has_custom_normals:
        return "custom normals"
    for modifier in ob.modifiers:
        group = getattr(modifier, "node_group", None)
        if modifier.show_viewport and group and group.name.startswith("Smooth by Angle"):
            return "a Smooth by Angle modifier"
    return ""


class SharpByMaterialSettings(bpy.types.PropertyGroup):
    no_material_angle: FloatProperty(
        name="No Material",
        description="Angle limit for faces without a material",
        subtype='ANGLE', min=0.0, max=pi, default=DEFAULT_ANGLE,
    )
    mark_borders: BoolProperty(
        name="Mark Material Borders",
        description="Also mark every edge between two different materials, whatever its angle",
    )
    mark_uv_borders: BoolProperty(
        name="Mark UV Borders",
        description="Also mark every edge where the active UV map is split, whatever its angle. "
                    "Useful before baking a normal map",
    )
    keep_existing: BoolProperty(
        name="Keep Existing Sharp Edges",
        description="Only add sharp edges. When off, edges under the limit are cleared, "
                    "including the ones you marked by hand",
    )
    shade_smooth: BoolProperty(
        name="Shade Smooth",
        description="Set all faces to smooth shading. Sharp edges are not visible on flat faces",
        default=True,
    )


class MESH_OT_sharp_by_material(bpy.types.Operator):
    """Mark the sharp edges of all selected objects, using the angle of each material"""
    bl_idname = "mesh.sharp_by_material"
    bl_label = "Mark Sharp by Material"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        if context.mode not in {'OBJECT', 'EDIT_MESH'}:
            cls.poll_message_set("Switch to Object or Edit Mode")
            return False
        if not selected_meshes(context):
            cls.poll_message_set("Select at least one mesh object")
            return False
        return True

    def execute(self, context):
        settings = context.scene.sharp_by_material
        done = marked = skipped = 0
        conflicts = {}
        without_uvs = 0
        for ob in selected_meshes(context):
            mesh = ob.data
            if not mesh.is_editable:
                skipped += 1
                continue
            if mesh.is_editmode:
                ob.update_from_editmode()
            sharp = compute_sharp(ob, settings)
            write_sharp(mesh, sharp, settings.shade_smooth)
            done += 1
            marked += int(np.count_nonzero(sharp))
            if settings.mark_uv_borders and not mesh.uv_layers:
                without_uvs += 1
            conflict = shading_conflict(ob)
            if conflict:
                conflicts.setdefault(conflict, []).append(ob.name)

        if skipped:
            self.report({'WARNING'}, f"Skipped {skipped} linked mesh(es) that cannot be edited")
        if without_uvs:
            self.report({'WARNING'}, f"{without_uvs} mesh(es) have no UV map, so no UV borders")
        for conflict, names in conflicts.items():
            more = f" and {len(names) - 1} more" if len(names) > 1 else ""
            self.report({'WARNING'}, f"{names[0]}{more}: {conflict} may hide the result")
        if not done:
            return {'CANCELLED'}
        self.report({'INFO'}, f"{marked} sharp edges on {done} mesh(es)")
        return {'FINISHED'}


class VIEW3D_PT_sharp_by_material(bpy.types.Panel):
    bl_label = "Sharp by Material"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Sharp"

    def draw(self, context):
        layout = self.layout
        settings = context.scene.sharp_by_material
        objects = selected_meshes(context)

        if objects:
            materials, has_empty = materials_of(objects)
            col = layout.column(align=True)
            for mat in materials:
                row = col.split(factor=0.6, align=True)
                row.label(text=mat.name, icon_value=layout.icon(mat))
                row.prop(mat, "sharp_by_material_angle", text="")
            if has_empty:
                row = col.split(factor=0.6, align=True)
                row.label(text="No Material", icon='MATERIAL')
                row.prop(settings, "no_material_angle", text="")
        else:
            layout.label(text="Select mesh objects", icon='INFO')

        col = layout.column()
        col.prop(settings, "mark_borders")
        col.prop(settings, "mark_uv_borders")
        col.prop(settings, "keep_existing")
        col.prop(settings, "shade_smooth")
        layout.operator(MESH_OT_sharp_by_material.bl_idname, text="Mark Sharp Edges")


classes = (
    SharpByMaterialSettings,
    MESH_OT_sharp_by_material,
    VIEW3D_PT_sharp_by_material,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.Scene.sharp_by_material = PointerProperty(type=SharpByMaterialSettings)
    bpy.types.Material.sharp_by_material_angle = FloatProperty(
        name="Sharp Angle",
        description="Edges of this material are sharp above this angle. "
                    "At 180 degrees, no edge is sharp",
        subtype='ANGLE', min=0.0, max=pi, default=DEFAULT_ANGLE,
    )


def unregister():
    del bpy.types.Material.sharp_by_material_angle
    del bpy.types.Scene.sharp_by_material
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
