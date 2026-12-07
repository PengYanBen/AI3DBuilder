"""
生成 Phase 1.5 测试语料库 — 10 类不同结构特征的 GLB 模型

所有模型使用 Blender 后台模式生成，导出为 GLB 格式。
这些模型是程序化生成的，无版权限制。
"""

import bpy
import bmesh
import math
import os
import struct
from mathutils import Vector, Matrix

OUTPUT_DIR = r"D:\godotLearn\AI3DEnvironmentBuilder\tests\fixtures\corpus"


def clear_scene():
    """清空场景"""
    bpy.ops.wm.read_factory_settings(use_empty=True)


def export_glb(filepath):
    """导出为 GLB"""
    os.makedirs(os.path.dirname(filepath), exist_ok=True)
    bpy.ops.export_scene.gltf(
        filepath=filepath,
        export_format='GLB',
        export_apply=True,
        export_yup=True,  # glTF 标准: +Y up
    )


def create_material(name, color=(0.8, 0.2, 0.2, 1.0), alpha=1.0):
    """创建 Principled BSDF 材质"""
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = color
        if alpha < 1.0:
            bsdf.inputs["Alpha"].default_value = alpha
            mat.blend_method = 'BLEND'
    return mat


# ─── 1. Single-mesh static model ───
def make_01_single_mesh():
    """单个 mesh 的静态模型 — 一个简单房子形状"""
    clear_scene()
    mesh = bpy.data.meshes.new("HouseMesh")
    obj = bpy.data.objects.new("House", mesh)
    bpy.context.scene.collection.objects.link(obj)

    bm = bmesh.new()
    # 房子主体 (立方体)
    bmesh.ops.create_cube(bm, size=2.0)
    # 屋顶 (锥体)
    top_verts = [v for v in bm.verts if v.co.z > 0.5]
    if top_verts:
        center = Vector((0, 0, 1.5))
        for v in top_verts:
            v.co = center + (v.co - Vector((0, 0, 1.0))) * 0.3
    bm.to_mesh(mesh)
    bm.free()

    mat = create_material("HouseMat", (0.6, 0.4, 0.2, 1.0))
    obj.data.materials.append(mat)
    export_glb(os.path.join(OUTPUT_DIR, "01_single_mesh.glb"))


# ─── 2. Multi-object building model ───
def make_02_multi_object():
    """多对象建筑模型 — 墙体+屋顶+门"""
    clear_scene()

    # 墙体
    bpy.ops.mesh.primitive_cube_add(size=2, location=(0, 0, 1))
    wall = bpy.context.active_object
    wall.name = "Wall"
    wall_mat = create_material("WallMat", (0.7, 0.7, 0.7, 1.0))
    wall.data.materials.append(wall_mat)

    # 屋顶
    bpy.ops.mesh.primitive_cone_add(radius1=1.2, depth=0.8, location=(0, 0, 2.4))
    roof = bpy.context.active_object
    roof.name = "Roof"
    roof_mat = create_material("RoofMat", (0.5, 0.2, 0.1, 1.0))
    roof.data.materials.append(roof_mat)

    # 门
    bpy.ops.mesh.primitive_cube_add(size=0.6, location=(0, 1.0, 0.3))
    door = bpy.context.active_object
    door.name = "Door"
    door.scale = (0.5, 0.1, 1.0)
    door_mat = create_material("DoorMat", (0.3, 0.15, 0.05, 1.0))
    door.data.materials.append(door_mat)

    export_glb(os.path.join(OUTPUT_DIR, "02_multi_object.glb"))


# ─── 3. Nested node hierarchy ───
def make_03_nested_hierarchy():
    """嵌套节点层级 — Parent/Child/Grandchild"""
    clear_scene()

    # Root empty
    root = bpy.data.objects.new("Building", None)
    bpy.context.scene.collection.objects.link(root)

    # Floor 1
    floor1 = bpy.data.objects.new("Floor1", None)
    floor1.parent = root
    floor1.location = (0, 0, 0)
    bpy.context.scene.collection.objects.link(floor1)

    # Wall on floor 1
    bpy.ops.mesh.primitive_cube_add(size=1.5, location=(0, 0, 0.75))
    wall1 = bpy.context.active_object
    wall1.name = "Wall1"
    wall1.parent = floor1

    # Floor 2
    floor2 = bpy.data.objects.new("Floor2", None)
    floor2.parent = root
    floor2.location = (0, 0, 1.5)
    bpy.context.scene.collection.objects.link(floor2)

    # Wall on floor 2
    bpy.ops.mesh.primitive_cube_add(size=1.5, location=(0, 0, 2.25))
    wall2 = bpy.context.active_object
    wall2.name = "Wall2"
    wall2.parent = floor2

    mat = create_material("NestedMat", (0.5, 0.5, 0.8, 1.0))
    wall1.data.materials.append(mat)
    wall2.data.materials.append(mat)

    export_glb(os.path.join(OUTPUT_DIR, "03_nested_hierarchy.glb"))


# ─── 4. Model with multiple materials ───
def make_04_multi_material():
    """多材质模型 — 一个 mesh 有 3 个材质槽"""
    clear_scene()

    bpy.ops.mesh.primitive_cube_add(size=2, location=(0, 0, 1))
    obj = bpy.context.active_object
    obj.name = "MultiMatCube"

    mat1 = create_material("RedMat", (0.8, 0.1, 0.1, 1.0))
    mat2 = create_material("GreenMat", (0.1, 0.8, 0.1, 1.0))
    mat3 = create_material("BlueMat", (0.1, 0.1, 0.8, 1.0))

    obj.data.materials.append(mat1)
    obj.data.materials.append(mat2)
    obj.data.materials.append(mat3)

    # 分配不同面到不同材质
    for i, poly in enumerate(obj.data.polygons):
        poly.material_index = i % 3

    export_glb(os.path.join(OUTPUT_DIR, "04_multi_material.glb"))


# ─── 5. Model with embedded textures ───
def make_05_embedded_texture():
    """带嵌入纹理的模型"""
    clear_scene()

    bpy.ops.mesh.primitive_cube_add(size=2, location=(0, 0, 1))
    obj = bpy.context.active_object
    obj.name = "TexturedCube"

    mat = bpy.data.materials.new("TexturedMat")
    mat.use_nodes = True
    # 清除默认节点，重新创建
    mat.node_tree.nodes.clear()
    bsdf = mat.node_tree.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (300, 0)
    output = mat.node_tree.nodes.new("ShaderNodeOutputMaterial")
    output.location = (600, 0)
    mat.node_tree.links.new(bsdf.outputs["BSDF"], output.inputs["Surface"])

    # 创建一个程序化纹理图像
    img = bpy.data.images.new("TestTexture", 64, 64)
    # 填充棋盘格图案
    pixels = []
    for y in range(64):
        for x in range(64):
            if (x // 8 + y // 8) % 2 == 0:
                pixels.extend([1.0, 0.0, 0.0, 1.0])  # Red
            else:
                pixels.extend([0.0, 0.0, 1.0, 1.0])  # Blue
    img.pixels = pixels
    img.pack()  # 嵌入到文件中

    tex_node = mat.node_tree.nodes.new("ShaderNodeTexImage")
    tex_node.location = (0, 0)
    tex_node.image = img
    mat.node_tree.links.new(tex_node.outputs["Color"], bsdf.inputs["Base Color"])

    obj.data.materials.append(mat)
    export_glb(os.path.join(OUTPUT_DIR, "05_embedded_texture.glb"))


# ─── 6. Model with non-default origin/pivot ───
def make_06_offset_origin():
    """非默认原点/枢轴 — mesh 几何体偏离原点"""
    clear_scene()

    # 创建一个立方体，但将其几何体偏移
    mesh = bpy.data.meshes.new("OffsetMesh")
    obj = bpy.data.objects.new("OffsetCube", mesh)
    obj.location = (2.0, 3.0, 0.0)  # 对象原点在 (2,3,0)
    bpy.context.scene.collection.objects.link(obj)

    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    # 将几何体偏移，使原点不在几何体中心
    for v in bm.verts:
        v.co += Vector((0.5, 0.5, 0.5))  # 几何体在 (2.5..3.5, 3.5..4.5, 0.5..1.5)
    bm.to_mesh(mesh)
    bm.free()

    mat = create_material("OffsetMat", (0.8, 0.6, 0.2, 1.0))
    obj.data.materials.append(mat)
    export_glb(os.path.join(OUTPUT_DIR, "06_offset_origin.glb"))


# ─── 7. Model with non-uniform scale ───
def make_07_non_uniform_scale():
    """非均匀缩放模型 — X:2, Y:0.5, Z:1"""
    clear_scene()

    bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, 0.5))
    obj = bpy.context.active_object
    obj.name = "NonUniformCube"
    obj.scale = (2.0, 0.5, 1.0)  # 非均匀缩放

    mat = create_material("NonUniformMat", (0.2, 0.8, 0.4, 1.0))
    obj.data.materials.append(mat)
    export_glb(os.path.join(OUTPUT_DIR, "07_non_uniform_scale.glb"))


# ─── 8. Model with rotated objects ───
def make_08_rotated():
    """旋转对象模型 — 45度绕 Z 轴旋转"""
    clear_scene()

    # 旋转的立方体
    bpy.ops.mesh.primitive_cube_add(size=1.5, location=(0, 0, 0.75))
    obj1 = bpy.context.active_object
    obj1.name = "RotatedCube"
    obj1.rotation_euler = (0, 0, math.radians(45))

    mat1 = create_material("RotatedMat", (0.6, 0.3, 0.9, 1.0))
    obj1.data.materials.append(mat1)

    # 另一个不同旋转的对象
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(1.5, 0, 0.5))
    obj2 = bpy.context.active_object
    obj2.name = "TiltedCube"
    obj2.rotation_euler = (math.radians(30), math.radians(15), 0)

    mat2 = create_material("TiltedMat", (0.9, 0.5, 0.1, 1.0))
    obj2.data.materials.append(mat2)

    export_glb(os.path.join(OUTPUT_DIR, "08_rotated.glb"))


# ─── 9. Model with transparent materials ───
def make_09_transparent():
    """透明材质模型"""
    clear_scene()

    # 不透明基底
    bpy.ops.mesh.primitive_cube_add(size=2, location=(0, 0, 1))
    base = bpy.context.active_object
    base.name = "OpaqueBase"
    mat_base = create_material("OpaqueMat", (0.5, 0.5, 0.5, 1.0))
    base.data.materials.append(mat_base)

    # 半透明窗户
    bpy.ops.mesh.primitive_cube_add(size=0.4, location=(0, 1.0, 1.0))
    window = bpy.context.active_object
    window.name = "TransparentWindow"
    mat_window = create_material("TransparentMat", (0.3, 0.5, 0.9, 0.3))
    window.data.materials.append(mat_window)

    export_glb(os.path.join(OUTPUT_DIR, "09_transparent.glb"))


# ─── 10. Model with missing/invalid texture references ───
def make_10_missing_texture():
    """缺失/无效纹理引用的模型 — 材质引用不存在的纹理"""
    clear_scene()

    bpy.ops.mesh.primitive_cube_add(size=2, location=(0, 0, 1))
    obj = bpy.context.active_object
    obj.name = "MissingTexCube"

    mat = bpy.data.materials.new("MissingTexMat")
    mat.use_nodes = True
    mat.node_tree.nodes.clear()
    bsdf = mat.node_tree.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (300, 0)
    output = mat.node_tree.nodes.new("ShaderNodeOutputMaterial")
    output.location = (600, 0)
    mat.node_tree.links.new(bsdf.outputs["BSDF"], output.inputs["Surface"])

    # 创建一个引用不存在文件的纹理节点
    tex_node = mat.node_tree.nodes.new("ShaderNodeTexImage")
    tex_node.location = (0, 0)
    # 不设置 image — 模拟缺失纹理
    mat.node_tree.links.new(tex_node.outputs["Color"], bsdf.inputs["Base Color"])

    obj.data.materials.append(mat)
    export_glb(os.path.join(OUTPUT_DIR, "10_missing_texture.glb"))


# ─── 额外: 非对称模型用于坐标系验证 ───
def make_11_asymmetric():
    """非对称模型 — 用于验证坐标系方向"""
    clear_scene()

    # L 形建筑
    mesh = bpy.data.meshes.new("LShapeMesh")
    obj = bpy.data.objects.new("LShape", mesh)
    bpy.context.scene.collection.objects.link(obj)

    bm = bmesh.new()
    # 创建 L 形: 主体 + 侧翼
    # 主体: 2x2x2 立方体
    bmesh.ops.create_cube(bm, size=2.0)
    # 移动到中心在 (0,0,1)
    for v in bm.verts:
        v.co.z += 1.0

    # 侧翼: 1x1x1 立方体在 +X 方向
    bm2 = bmesh.new()
    bmesh.ops.create_cube(bm2, size=1.0)
    for v in bm2.verts:
        v.co += Vector((1.5, 0, 0.5))

    # 合并
    bm.verts.ensure_lookup_table()
    bm.edges.ensure_lookup_table()
    bm.faces.ensure_lookup_table()
    for v in bm2.verts:
        bm.verts.new(v.co)
    bm.verts.ensure_lookup_table()
    # 简化: 直接创建新面
    bm.to_mesh(mesh)
    bm.free()
    bm2.free()

    # 用更简单的方式: 两个独立对象
    clear_scene()

    bpy.ops.mesh.primitive_cube_add(size=2, location=(0, 0, 1))
    main = bpy.context.active_object
    main.name = "LMain"

    bpy.ops.mesh.primitive_cube_add(size=1, location=(1.5, 0, 0.5))
    wing = bpy.context.active_object
    wing.name = "LWing"

    mat = create_material("LShapeMat", (0.7, 0.3, 0.5, 1.0))
    main.data.materials.append(mat)
    wing.data.materials.append(mat)

    export_glb(os.path.join(OUTPUT_DIR, "11_asymmetric.glb"))


# 执行所有生成函数
generators = [
    make_01_single_mesh,
    make_02_multi_object,
    make_03_nested_hierarchy,
    make_04_multi_material,
    make_05_embedded_texture,
    make_06_offset_origin,
    make_07_non_uniform_scale,
    make_08_rotated,
    make_09_transparent,
    make_10_missing_texture,
    make_11_asymmetric,
]

for i, gen_func in enumerate(generators):
    try:
        gen_func()
        print(f"OK: {gen_func.__name__}")
    except Exception as e:
        print(f"FAIL: {gen_func.__name__}: {e}")

print("CORPUS_GENERATION_COMPLETE")
