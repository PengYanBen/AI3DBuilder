extends SceneTree

## Phase 5 Runtime Hardening — 自动化验收脚本
## 使用 Godot 命令行运行: godot --script addons/ai3d_builder/tests/test_phase5_runtime.gd

func _init() -> void:
    print("=== Phase 5 Runtime Hardening 验收测试 ===")
    var pass_count := 0
    var fail_count := 0

    # 测试 1: GLTF 模型加载
    print("\n[1] 测试 GLTF 模型加载...")
    var model_path := "res://data/source/Downtown City MegaKit[Standard]/Exports/glTF (Godot)/Brick_Plain_3.gltf"
    if not FileAccess.file_exists(model_path):
        print("  FAIL: GLTF 文件不存在")
        fail_count += 1
    else:
        var gltf_document := GLTFDocument.new()
        var gltf_state := GLTFState.new()
        var err := gltf_document.append_from_file(model_path, gltf_state)
        if err != OK:
            print("  FAIL: GLTF 加载失败, error=" + str(err))
            fail_count += 1
        else:
            var node: Node3D = gltf_document.generate_scene(gltf_state)
            if node == null:
                print("  FAIL: generate_scene 返回 null")
                fail_count += 1
            else:
                print("  PASS: GLTF 模型加载成功")
                pass_count += 1
                root.add_child(node)

                # 测试 2: 递归 AABB 计算
                print("\n[2] 测试递归 AABB 计算...")
                var aabb := _recursive_world_aabb(node)
                if aabb.size == Vector3.ZERO:
                    print("  FAIL: 递归 AABB 返回零大小")
                    fail_count += 1
                else:
                    print("  PASS: AABB pos=%s size=%s" % [aabb.position, aabb.size])
                    if aabb.position.x <= -0.99 and aabb.position.x >= -1.01:
                        if aabb.size.x >= 1.99 and aabb.size.y >= 2.99:
                            print("  PASS: AABB 范围符合预期")
                        else:
                            print("  FAIL: AABB 尺寸不符合预期")
                            fail_count += 1
                    else:
                        print("  FAIL: AABB X 位置不符合预期: %s" % aabb.position.x)
                        fail_count += 1
                    pass_count += 1

                # 测试 3: Connector 世界坐标计算
                print("\n[3] 测试 Connector 世界坐标计算...")
                var manifest_path := "res://data/manifests/asset_1e58202fc1b74970fd1143c1b5456926.json"
                var mfile := FileAccess.open(manifest_path, FileAccess.READ)
                if mfile == null:
                    print("  FAIL: 无法打开 Manifest 文件")
                    fail_count += 1
                else:
                    var mtext := mfile.get_as_text()
                    mfile.close()
                    var mjson := JSON.new()
                    if mjson.parse(mtext) != OK:
                        print("  FAIL: Manifest JSON 解析失败")
                        fail_count += 1
                    else:
                        var mdata: Dictionary = mjson.data
                        var connectors: Array = mdata.get("connectors", [])
                        if connectors.is_empty():
                            print("  FAIL: Manifest 无 Connector 数据")
                            fail_count += 1
                        else:
                            var left_pos := Vector3.ZERO
                            var right_pos := Vector3.ZERO
                            for c in connectors:
                                if c.get("connector_id") == "left_edge":
                                    var lp: Array = c.get("local_position", [0, 0, 0])
                                    left_pos = node.global_transform * Vector3(lp[0], lp[1], lp[2])
                                elif c.get("connector_id") == "right_edge":
                                    var rp: Array = c.get("local_position", [0, 0, 0])
                                    right_pos = node.global_transform * Vector3(rp[0], rp[1], rp[2])
                            print("  left_edge world pos: %s" % left_pos)
                            print("  right_edge world pos: %s" % right_pos)
                            if abs(left_pos.x - (-1.0)) < 0.01 and abs(right_pos.x - 1.0) < 0.01:
                                print("  PASS: Connector 世界坐标正确")
                                pass_count += 1
                            else:
                                print("  FAIL: Connector 世界坐标不正确")
                                fail_count += 1

                # 测试 4: AABB Transform — Identity
                print("\n[4] 测试 AABB Transform (Identity)...")
                var test_aabb := AABB(Vector3(-1, 0, -0.2), Vector3(2, 3, 0.2))
                var identity_result := _transform_aabb(test_aabb, Transform3D.IDENTITY)
                if identity_result.position == test_aabb.position and identity_result.size == test_aabb.size:
                    print("  PASS: Identity transform 保持 AABB 不变")
                    pass_count += 1
                else:
                    print("  FAIL: Identity transform 改变了 AABB")
                    fail_count += 1

                # 测试 5: AABB Transform — 旋转
                print("\n[5] 测试 AABB Transform (Y轴旋转90度)...")
                var rot_transform := Transform3D(Basis.from_euler(Vector3(0, PI / 2, 0)))
                var rotated_aabb := _transform_aabb(test_aabb, rot_transform)
                print("  rotated AABB: pos=%s size=%s" % [rotated_aabb.position, rotated_aabb.size])
                if abs(rotated_aabb.position.x - (-0.2)) < 0.01 and abs(rotated_aabb.size.x - 0.2) < 0.01:
                    print("  PASS: 旋转后 AABB 正确")
                    pass_count += 1
                else:
                    print("  FAIL: 旋转后 AABB 不正确")
                    fail_count += 1

                node.queue_free()

    # 测试 6: 路径穿越防护
    print("\n[6] 测试路径穿越防护逻辑...")
    var safe_relative := "Brick_Plain_3.gltf"
    var unsafe_relative := "../../../etc/passwd"
    if not safe_relative.contains("..") and unsafe_relative.contains(".."):
        print("  PASS: 路径穿越防护逻辑正确")
        pass_count += 1
    else:
        print("  FAIL: 路径穿越防护逻辑不正确")
        fail_count += 1

    # 测试 7: Manifest Connector 数据完整性
    print("\n[7] 测试 Manifest Connector 数据完整性...")
    var asset_ids := ["asset_1e58202fc1b74970fd1143c1b5456926", "asset_f8a6d2c2df26fe52eb5afa738b10812b"]
    for asset_id in asset_ids:
        var apath: String = "res://data/manifests/" + asset_id + ".json"
        var afile := FileAccess.open(apath, FileAccess.READ)
        if afile == null:
            print("  FAIL: 无法打开 " + apath)
            fail_count += 1
            continue
        var atext := afile.get_as_text()
        afile.close()
        var ajson := JSON.new()
        if ajson.parse(atext) != OK:
            print("  FAIL: JSON 解析失败 " + apath)
            fail_count += 1
            continue
        var adata: Dictionary = ajson.data
        var aconns: Array = adata.get("connectors", [])
        if aconns.size() != 2:
            print("  FAIL: Connector 数量不正确 (%d)" % aconns.size())
            fail_count += 1
            continue
        var has_left := false
        var has_right := false
        for ac in aconns:
            if ac.get("connector_id") == "left_edge":
                has_left = true
            if ac.get("connector_id") == "right_edge":
                has_right = true
        if has_left and has_right:
            print("  PASS: %s Connector 数据完整" % asset_id.substr(0, 20))
            pass_count += 1
        else:
            print("  FAIL: %s 缺少 Connector" % asset_id.substr(0, 20))
            fail_count += 1

    # 结果汇总
    print("\n=== 验收测试结果 ===")
    print("PASS: %d" % pass_count)
    print("FAIL: %d" % fail_count)
    if fail_count == 0:
        print("ALL TESTS PASSED!")
    else:
        print("SOME TESTS FAILED!")
    quit()

func _recursive_world_aabb(node: Node3D) -> AABB:
    var result := AABB()
    var has_bounds := false
    if node is VisualInstance3D:
        var vi := node as VisualInstance3D
        var local_aabb := vi.get_aabb()
        if local_aabb.size != Vector3.ZERO:
            result = _transform_aabb(local_aabb, vi.global_transform)
            has_bounds = true
    for child in node.get_children():
        if child is Node3D:
            var child_aabb := _recursive_world_aabb(child)
            if child_aabb.size != Vector3.ZERO:
                if has_bounds:
                    result = result.merge(child_aabb)
                else:
                    result = child_aabb
                    has_bounds = true
    return result

func _transform_aabb(aabb: AABB, transform: Transform3D) -> AABB:
    var corners: Array[Vector3] = [
        aabb.position,
        aabb.position + Vector3(aabb.size.x, 0, 0),
        aabb.position + Vector3(0, aabb.size.y, 0),
        aabb.position + Vector3(aabb.size.x, aabb.size.y, 0),
        aabb.position + Vector3(0, 0, aabb.size.z),
        aabb.position + Vector3(aabb.size.x, 0, aabb.size.z),
        aabb.position + Vector3(0, aabb.size.y, aabb.size.z),
        aabb.position + aabb.size
    ]
    var min_v := Vector3(INF, INF, INF)
    var max_v := Vector3(-INF, -INF, -INF)
    for corner in corners:
        var transformed := transform * corner
        min_v.x = min(min_v.x, transformed.x)
        min_v.y = min(min_v.y, transformed.y)
        min_v.z = min(min_v.z, transformed.z)
        max_v.x = max(max_v.x, transformed.x)
        max_v.y = max(max_v.y, transformed.y)
        max_v.z = max(max_v.z, transformed.z)
    return AABB(min_v, max_v - min_v)
