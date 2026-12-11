"""Building-use classification from the Beijing 2021 project archive.

Adapted from match_poi_buildings_type_Landuse.py (Cao et al.).
Preserves the study's POI matching and CULU/EULUC classification rules.
"""

import re

import geopandas as gpd
import numpy as np
import rtree
from shapely.validation import make_valid


def match_poi_to_buildings(buildings, pois, buffer_dist=0.00003):
    """将POI点匹配到最近的建筑物

    参数:
    buildings (geopandas.GeoDataFrame): 建筑物数据集
    pois (geopandas.GeoDataFrame): 兴趣点数据集
    buffer_dist (float): 缓冲匹配距离（单位：度）

    返回:
    dict: 匹配结果字典，建筑物ID为键，对应POI列表为值
    """

    # 创建R树空间索引以提高查询效率
    idx = rtree.index.Index()
    # 预计算边界以提高性能
    bounds_list = [geom.bounds for geom in buildings.geometry]

    # 遍历所有建筑物几何体，构建索引
    for i, bounds in enumerate(bounds_list):
        # 插入操作：将每个建筑物的边界框(bounds)插入索引
        # 参数：对象ID、边界框(minx, miny, maxx, maxy)
        idx.insert(i, bounds)

    # 创建匹配字典：键为建筑物索引，值为POI列表
    matches = {i: [] for i in range(len(buildings))}
    print("开始第一阶段匹配(位置匹配)...")
    # 第一步：直接相交匹配
    # 遍历所有POI点
    direct_match_count = 0
    for poi_idx, poi_row in pois.iterrows():
        # 获取当前POI的几何对象
        poi_geom = poi_row.geometry

        # 使用空间索引查询可能与当前POI相交的建筑物
        # intersection()方法: 返回与查询边界框相交的所有对象ID
        potential_buildings = list(idx.intersection(poi_geom.bounds))

        # 检查每个潜在建筑物
        for building_idx in potential_buildings:
            # 获取建筑物的几何对象
            building_geom = buildings.geometry.iloc[building_idx]

            # 检查POI是否实际位于建筑物内/边界上
            # intersects()方法: 判断两个几何对象是否相交
            if poi_geom.intersects(building_geom):
                # 如果相交，将POI添加到匹配列表
                matches[building_idx].append(poi_row)
                direct_match_count += 1
                break  # 一个POI只匹配到一个建筑

    # 获取未匹配的POI
    total_pois = len(pois)
    # 首先获取所有已匹配的POI索引
    matched_poi_ids = [p.name for b in matches.values() for p in b]
    # 然后在原始POI数据中过滤出未匹配的
    unmatched_pois = pois[~pois.index.isin(matched_poi_ids)]
    print(f"直接匹配成功: {direct_match_count}/{total_pois} POIs")
    print(f"未匹配POI数量: {len(unmatched_pois)}")

    # 第二步：缓冲匹配
    # 遍历未匹配的POI
    if len(unmatched_pois) > 0:
        print(f"开始第二阶段匹配(缓冲匹配, 距离={buffer_dist}度)...")
        buffer_match_count = 0
        for poi_idx, poi_row in unmatched_pois.iterrows():
            # 获取当前极小的几何对象
            poi_geom = poi_row.geometry

            # 在POI周围创建缓冲区域并获取其边界
            # buffer()方法: 创建POI周围的缓冲区域（圆形）
            buffered_geom = poi_geom.buffer(buffer_dist)

            # 使用空间索引查询可能与缓冲区域相交的建筑物
            potential_buildings = list(idx.intersection(buffered_geom.bounds))

            # 寻找最近建筑
            closest_building = None
            min_distance = float('inf')

            # 检查每个潜在建筑物
            for building_idx in potential_buildings:
                # 获取建筑物的几何对象
                building_geom = buildings.geometry.iloc[building_idx]

                # 计算POI到建筑物的距离
                # distance()方法: 计算两个几何对象之间的最小欧几里得距离
                dist = poi_geom.distance(building_geom)

                if dist < min_distance:
                    min_distance = dist
                    closest_building = building_idx

            # 检查距离是否在缓冲内
            if closest_building is not None and min_distance <= buffer_dist:
                matches[closest_building].append(poi_row)
                buffer_match_count += 1

        print(f"缓冲匹配成功: {buffer_match_count} POIs")

    # 最终统计
    total_matched = sum(len(v) for v in matches.values())
    print(f"总匹配率: {total_matched}/{total_pois} ({total_matched/total_pois:.1%})")
    # 返回最终的匹配结果字典
    return matches

# 步骤3: 建筑类型分类（根据类型规则）
def classify_rule(commercial, public, residential):
    # 5. 分类决策逻辑（增强优先级规则）
    if commercial and public:
        return "商公混合"
    elif commercial and residential:
        return "商住混合"
    elif residential and public:
        return "住公混合"
    elif residential:
        return "住宅"
    elif commercial:
        return "商业"
    elif public:
        return "公共"
    else:
        return "其他"

def classify_building_from_pois(poi_list):
    """根据POI类型分类建筑，符合新规则"""
    # 1. 准备数据结构
    # 创建集合存储类别信息
    categories = set()  # 存储所有小类(子类别)

    # 2. 收集POI类别信息
    # 遍历建筑关联的所有POI
    for poi in poi_list:
        # 解析和处理小类别
        # 检查'full_type'字段是否存在且是字符串
        if isinstance(poi['full_type'], str):
            # 将小类别字符串用分号分割为列表
            # 分割多个值（使用 ; 或 | 分隔）
            sub_categories = re.split(r'[;|]', poi['full_type'])
            # 将分割后的小类别添加到集合（自动去重）
            categories.update(sub_categories)

    # 3. 定义分类规则和关键词
    # 住宅类关键词
    residential_subs = {"住宅区", "住宅小区", "楼栋号", "村庄级地名"} #住宅子类

    # 商业类关键词
    commercial_subs = {"住宿服务", "餐饮服务", "餐馆", "酒店"}  # 商业子类

    # 公共类关键词
    public_subs = {
        "科教文化场所", "科研机构", "学校", "政府机构及社会团体",
        "体育休闲服务", "医疗保健", "公司企业"
    }

    # 4. 检查各类标记
    residential = False
    commercial = False
    public = False

    # 住宅标记检查
    if any(sub in categories for sub in residential_subs):
        residential = True

    # 商业标记检查
    if any(sub in categories for sub in commercial_subs):
        commercial = True

    # 公共标记检查
    if any(sub in categories for sub in public_subs):
        public = True

    # 5. 分类决策逻辑
    return classify_rule(commercial, public, residential)

# 建筑类型分类（计算重叠面积）
def calculate_landuse_intersection(building_geom, landuse_geoms, landuse_idx):
    """计算建筑与土地利用的重叠面积"""
    area = 0.0
    possible_indices = list(landuse_idx.intersection(building_geom.bounds))

    for idx in possible_indices:
        lu_geom = landuse_geoms[idx]
        if building_geom.intersects(lu_geom):
            intersection = building_geom.intersection(lu_geom)
            if not intersection.is_empty:
                area += intersection.area
    return area

def add_landuse_area_columns(buildings, res_landuse, com_landuse, pub_landuse):
    """为建筑物添加与三种土地类型的重叠面积列"""
    # 只处理未分类建筑
    unclassified_mask = buildings["bld_type"].isin(['其他', '未分类'])
    if not unclassified_mask.any():
        print("所有建筑已分类，跳过土地利用面积计算")
        return buildings

    # 复制未分类建筑数据
    buildings_area = buildings.copy()

    # 添加三列重叠面积
    for col in ['res_area', 'com_area', 'pub_area']:
        if col not in buildings_area.columns:
            buildings_area[col] = 0.0

    # 转换到投影坐标系以获得准确面积
    original_crs = buildings_area.crs
    projected_crs = "EPSG:32650"  # UTM50N (北京区域)
    print("转换到投影坐标系进行面积计算...")
    buildings_area = buildings_area.to_crs(projected_crs)

    # 处理住宅土地利用
    if res_landuse is not None and len(res_landuse) > 0:
        print("处理CULU住宅土地类型...")
        res_landuse = res_landuse.to_crs(projected_crs)
        res_geoms = res_landuse.geometry.tolist()
        res_idx = rtree.index.Index()

        # 构建空间索引
        for i, geom in enumerate(res_geoms):
            if geom.is_valid:
                res_idx.insert(i, geom.bounds)

        # 为未分类建筑计算面积
        for idx in buildings_area.index[unclassified_mask]:
            building_geom = buildings_area.at[idx, 'geometry']
            area = calculate_landuse_intersection(building_geom, res_geoms, res_idx)
            buildings_area.at[idx, 'res_area'] = area

    # 处理商业土地利用
    if com_landuse is not None and len(com_landuse) > 0:
        print("处理CULU商业土地类型...")
        com_landuse = com_landuse.to_crs(projected_crs)
        com_geoms = com_landuse.geometry.tolist()
        com_idx = rtree.index.Index()

        # 构建空间索引
        for i, geom in enumerate(com_geoms):
            if geom.is_valid:
                com_idx.insert(i, geom.bounds)

        # 为未分类建筑计算面积
        for idx in buildings_area.index[unclassified_mask]:
            building_geom = buildings_area.at[idx, 'geometry']
            area = calculate_landuse_intersection(building_geom, com_geoms, com_idx)
            buildings_area.at[idx, 'com_area'] = area

    # 处理公共土地利用
    if pub_landuse is not None and len(pub_landuse) > 0:
        print("处理CULU公共土地类型...")
        pub_landuse = pub_landuse.to_crs(projected_crs)
        pub_geoms = pub_landuse.geometry.tolist()
        pub_idx = rtree.index.Index()

        # 构建空间索引
        for i, geom in enumerate(pub_geoms):
            if geom.is_valid:
                pub_idx.insert(i, geom.bounds)

        # 为未分类建筑计算面积
        for idx in buildings_area.index[unclassified_mask]:
            building_geom = buildings_area.at[idx, 'geometry']
            area = calculate_landuse_intersection(building_geom, pub_geoms, pub_idx)
            buildings_area.at[idx, 'pub_area'] = area

    # 转换回原始坐标系
    print("转换回原始坐标系...")
    buildings_area = buildings_area.to_crs(original_crs)

    # 合并结果
    buildings[['res_area', 'com_area', 'pub_area']] = buildings_area[['res_area', 'com_area', 'pub_area']]

    return buildings

def classify_buildings_by_area(buildings):
    """根据三类面积分类建筑"""
    print("根据面积分类建筑...")

    # 只处理未分类建筑
    unclassified_mask = buildings["bld_type"].isin(['其他', '未分类'])

    # 创建类别数组
    types = np.array(['未分类'] * len(buildings))

    for idx in buildings.index[unclassified_mask]:
        res_area = buildings.at[idx, 'res_area']
        com_area = buildings.at[idx, 'com_area']
        pub_area = buildings.at[idx, 'pub_area']

        # 创建类别标记
        residential = res_area > 0
        commercial = com_area > 0
        public = pub_area > 0

        # 如果有多个类别，根据面积优先级分类
        if residential + commercial + public > 1:
            # 找出最大面积类型
            areas = {'住宅': res_area, '商业': com_area, '公共': pub_area}
            max_type = max(areas, key=areas.get)

            # 如果有相同面积的，按优先级选择: 公共 > 商业 > 住宅
            if res_area == com_area == pub_area:
                types[idx] = "公共"  # 公共优先级最高
            elif res_area == com_area:
                types[idx] = "商住混合"
            elif res_area == pub_area:
                types[idx] = "住公混合"
            elif com_area == pub_area:
                types[idx] = "商公混合"
            else:
                types[idx] = max_type
        else:
            # 单一类别
            if residential:
                types[idx] = "住宅"
            elif commercial:
                types[idx] = "商业"
            elif public:
                types[idx] = "公共"

    # 更新建筑类型
    buildings.loc[unclassified_mask, 'bld_type'] = types[unclassified_mask]

    # 删除临时面积列
    buildings.drop(columns=['res_area', 'com_area', 'pub_area'], inplace=True)

    # 统计结果
    classified_count = unclassified_mask.sum() - (buildings['bld_type'] == '未分类').sum()
    print(f"基于面积分类成功: {classified_count}栋建筑")

    return buildings

# 使用Land use (EULUC_China 2018 10m)进一步分类
def reclassify_buildings_from_EULUC(buildings, landuse):
    """
    根据土地利用数据重新分类未分类建筑物

    参数:
    buildings (gpd.GeoDataFrame): 建筑物数据，必须包含几何列和'bld_type'列
    landuse (gpd.GeoDataFrame): 土地利用数据，必须包含'Level2'属性和几何列

    返回:
    gpd.GeoDataFrame: 更新后的建筑物数据
    """
    if landuse is None or len(landuse) == 0:
        print("警告: 无土地利用数据可用，跳过重新分类")
        return buildings

    # 检查必要的列是否存在
    if "bld_type" not in buildings.columns:
        raise ValueError("建筑物数据缺少'bld_type'列")

    if "Level2" not in landuse.columns:
        raise ValueError("土地利用数据缺少'Level2'列")

    # 1. 只处理未分类的建筑物
    unclassified_mask = buildings["bld_type"] == '未分类'
    if not unclassified_mask.any():
        print("没有未分类的建筑需要重新分类")
        return buildings

    unclassified = buildings[unclassified_mask].copy()
    total_unclassified = len(unclassified)
    print(f"开始处理未分类建筑物: {total_unclassified}个")

    # 2. 转换到投影坐标系以进行准确面积计算
    original_crs = buildings.crs
    projected_crs = "EPSG:32650"  # UTM50N (北京区域)
    print("转换到投影坐标系(EPSG:32650)进行空间分析...")
    unclassified = unclassified.to_crs(projected_crs)
    landuse = landuse.to_crs(projected_crs)

    # 3. 创建R树空间索引加速查询
    print("构建土地利用空间索引...")
    try:
        # 使用geopandas内置空间索引（如果尚未构建）
        if landuse.sindex is None:
            print("正在构建空间索引...")
            landuse.sindex  # 这会触发索引构建
        print("空间索引构建完成")
        use_builtin_index = True
    except Exception as e:
        print(f"创建空间索引失败: {e}")
        # 回退到原始方法
        print("使用手动构建的R树索引...")
        idx = rtree.index.Index()
        for i, geom in enumerate(landuse.geometry):
            if not geom.is_valid:
                geom = make_valid(geom)
            idx.insert(i, geom.bounds)
        use_builtin_index = False

    # 4. 对每个未分类建筑进行处理
    new_types = []

    # 进度计数器
    processed = 0
    update_interval = max(1, total_unclassified // 10)  # 每10%更新一次

    for i, row in unclassified.iterrows():
        building_geom = row.geometry

        # 更新进度
        processed += 1
        if processed % update_interval == 0 or processed == total_unclassified:
            print(f"进度: {processed}/{total_unclassified} ({processed/total_unclassified*100:.1f}%)")

        try:
            # 5. 使用空间索引找到所有可能相交的土地利用地块
            if use_builtin_index:
                # 使用geopandas内置索引
                possible_indices = list(landuse.sindex.intersection(building_geom.bounds))
                intersecting = landuse.iloc[possible_indices]
            else:
                # 使用回退的rtree索引
                possible_indices = list(idx.intersection(building_geom.bounds))
                intersecting = landuse.iloc[possible_indices]

            # 6. 计算与每个地块的重叠面积，找到最大重叠
            max_level = None
            max_intersection_area = 0.0

            for _, lu_row in intersecting.iterrows():
                # 检查是否实际相交
                if building_geom.intersects(lu_row.geometry):
                    # 计算重叠面积
                    intersection = building_geom.intersection(lu_row.geometry)
                    if not intersection.is_empty:
                        area = intersection.area
                        if area > max_intersection_area:
                            max_intersection_area = area
                            max_level = lu_row["Level2"]

            # 极速. 根据最大重叠地块的Level2分类
            if max_level is None:
                new_types.append("未分类")
            else:
                # 根据Level2属性设置标记
                residential = False
                commercial = False
                public = False

                if max_level == 101:
                    residential = True
                elif max_level == 202:
                    commercial = True
                elif max_level in {501, 502, 503}:
                    public = True

                # 应用分类规则
                new_types.append(classify_rule(commercial, public, residential))

        except Exception as e:
            print(f"处理建筑{i}失败: {e}")
            new_types.append("未分类")

    # 8. 更新原始建筑物数据
    buildings.loc[unclassified.index, "bld_type"] = new_types

    # 9. 转换回原始坐标系（如果变更过）
    if original_crs and original_crs != projected_crs:
        print("转换回原始坐标系...")
        buildings = buildings.to_crs(original_crs)

    # 10. 统计结果
    reclassified = [t for t in new_types if t != "未分类"]
    print(f"\n重新分类成功: {len(reclassified)}/{total_unclassified}")

    return buildings

# 步骤4: 计算层面积、经纬度等属性
# 建筑物面积计算函数
def calculate_building_areas(buildings):
    """
    计算建筑物的基底面积和总建筑面积
    (函数内处理坐标系转换)

    参数:
    buildings (geopandas.GeoDataFrame): 建筑物数据集

    返回:
    geopandas.GeoDataFrame: 包含新增面积属性的建筑物数据
    """
    print("计算建筑面积...")
    # 保存原始坐标系
    original_crs = buildings.crs

    # 1. 转换为投影坐标系计算面积
    if not original_crs or original_crs.is_geographic:
        epsg_code = "EPSG:32650"  # 北京标准投影坐标系
        print(f"使用北京标准投影坐标系:{epsg_code}计算面积")
        buildings = buildings.to_crs(epsg_code)
        calc_crs = epsg_code
    else:
        calc_crs = original_crs

    # 2. 处理楼层数
    if 'floor' not in buildings.columns:
        buildings['floor'] = 1
    else:
        try:
            buildings['floor'] = buildings['floor'].fillna(1).astype(int)
        except (ValueError, TypeError):
            buildings['floor'] = 1

    # 3. 计算基底面积
    buildings['floor_area'] = buildings.geometry.area

    # 4. 计算总建筑面积
    buildings['all_area'] = buildings['floor_area'] * buildings['floor']

    # 添加元数据
    buildings['area_unit'] = '平方米'
    # 5. 转回原始坐标系
    if original_crs and original_crs != calc_crs:
        buildings = buildings.to_crs(original_crs)

    return buildings

# 建筑物经纬度计算函数
