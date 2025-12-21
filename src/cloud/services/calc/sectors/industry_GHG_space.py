#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Carbon and Environmental Modeling and Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

import pandas as pd
import geopandas as gpd
import numpy as np
import re
from shapely.strtree import STRtree
from shapely.prepared import prep

# ------------------------------
# 工具函数：解析资本字符串
# ------------------------------
def parse_capital(capital_str):
    """
    解析资本字符串，提取数值部分（忽略单位）
    """
    if pd.isnull(capital_str) or capital_str == '':
        return np.nan
    
    # 尝试提取数字部分（可能包含逗号分隔符）和单位
    match = re.search(r'([\d,]+\.?\d*)', capital_str)
    if not match:
        return np.nan
    
    # 提取数值
    num_str = match.group(1)
    
    try:
        return float(num_str)
    except ValueError:
        return np.nan

# ------------------------------
# 工具函数：移除重复的企业点
# ------------------------------
def remove_duplicates(companies_df):
    """
    规则：
    1. 经纬度相同（小数点后3位）
    2. 组内企业优先按实缴资本排序（都有的情况）
    3. 组内存在任意无实缴资本的企业，则全部按注册资本排序
    4. 全部缺失则按首次出现记录保留
    """
    # 准备数据
    df = companies_df.copy()
       
    # 创建四舍五入后的经纬度列
    df['lat_rnd'] = df['纬度84'].round(4)
    df['lon_rnd'] = df['经度84'].round(4)
    
    # 解析资本列
    df['注册资本_parsed'] = df['注册资本'].apply(parse_capital)
    df['实缴资本_parsed'] = df['实缴资本'].apply(parse_capital)
    
    # 存储去重结果
    dedup_dfs = []
    
    for (lat, lon), group in df.groupby(['lat_rnd', 'lon_rnd']):
        # ===== 处理单点情况 =====
        if len(group) == 1:
            dedup_dfs.append(group)
            continue
        
        # 情况1: 所有企业都有实缴资本
        if group['实缴资本_parsed'].notna().all():
            sorted_group = group.sort_values('实缴资本_parsed', ascending=False)
        
        # 情况2: 存在没有实缴资本的企业（组内至少有一个无实缴资本）
        elif group['实缴资本_parsed'].isna().any():
            # 使用注册资本排序（缺失值排最后）
            sorted_group = group.sort_values('注册资本_parsed', 
                                           ascending=False, 
                                           na_position='last')
        
        # 情况3: 全部资本信息缺失
        else:
            sorted_group = group.sort_index()  # 按原始顺序排序
        
        # 取排序后的第一条记录
        dedup_dfs.append(sorted_group.iloc[[0]])
    
    # 合并所有结果
    result = pd.concat(dedup_dfs, ignore_index=True)
    
    # 删除临时列
    return result.drop(columns=['lat_rnd', 'lon_rnd'])

# ------------------------------
# 空间匹配：企业到工业地块
# ------------------------------
def spatial_match(companies_gdf, land_gdf, buffer_dist=50):
    """
    高效匹配企业点到工业地块（使用STRtree和批量处理）
    """
    # 添加唯一ID
    land_gdf = land_gdf.copy()
    land_gdf['land_id'] = np.arange(len(land_gdf))
    
    # 构建STRtree和预准备几何
    print("构建空间索引...")
    land_geoms = land_gdf.geometry.tolist()
    land_tree = STRtree(land_geoms)
    prepared_lands = [prep(geom) for geom in land_geoms]
    
    # 初始化结果列
    companies = companies_gdf.copy()
    companies['land_id'] = -1
    companies['distance'] = -1.0
    companies['match_type'] = "未匹配"
    
    # 获取所有企业点
    points = companies.geometry.tolist()
    indices = companies.index.tolist()
    
    # 第一阶段：精确匹配（点在面内或边界上）
    print("第一阶段：精确匹配...")
    for i, point in enumerate(points):
        # 使用预准备几何加速查询
        for land_idx in land_tree.query(point):
            if prepared_lands[land_idx].contains(point) or prepared_lands[land_idx].touches(point):
                companies.at[indices[i], 'land_id'] = land_gdf.iloc[land_idx]['land_id']
                companies.at[indices[i], 'distance'] = 0
                companies.at[indices[i], 'match_type'] = "精确匹配"
                break
    
    # 第二阶段：缓冲匹配（批量处理）
    print("第二阶段：缓冲匹配...")
    unmatched = companies[companies['land_id'] == -1]
    
    # 批量创建缓冲区
    buffered_points = [point.buffer(buffer_dist) for point in unmatched.geometry]
    
    # 批量查询候选地块
    for i, (idx, row) in enumerate(unmatched.iterrows()):
        point = row.geometry
        buffer_geom = buffered_points[i]
        
        # 查询所有可能的地块
        candidate_indices = land_tree.query(buffer_geom)
        
        min_dist = float('inf')
        closest_land_id = None
        
        for land_idx in candidate_indices:
            land_geom = land_geoms[land_idx]
            dist = point.distance(land_geom)
            
            if dist < min_dist and dist <= buffer_dist:
                min_dist = dist
                closest_land_id = land_gdf.iloc[land_idx]['land_id']
        
        if closest_land_id is not None:
            companies.at[idx, 'land_id'] = closest_land_id
            companies.at[idx, 'distance'] = min_dist
            companies.at[idx, 'match_type'] = "缓冲匹配"
    
    # 返回前过滤：只保留匹配成功的企业（land_id >= 0）
    matched_companies = companies[companies['land_id'] >= 0]
    
    return matched_companies, land_gdf

# ------------------------------
# 创建虚拟企业点
# ------------------------------
def create_virtual_enterprises(companies, land_gdf):
    """
    为未匹配到企业的地块创建虚拟企业点
    """
    # 获取已匹配的地块ID（排除未匹配的-1）
    matched_land_ids = companies['land_id'].unique()
    
    # 识别未匹配的地块
    unmatched_lands = land_gdf[~land_gdf['land_id'].isin(matched_land_ids)]
    
    if unmatched_lands.empty:
        return companies
    
    # 创建虚拟企业
    virtual_entries = []
    for _, land in unmatched_lands.iterrows():
        centroid = land.geometry.centroid
        
        virtual_entry = {
            '企业名称': f"代表企业_{land['land_id']}",
            '企业类型': '工业制造',
            '经营状态': 'N/A',
            '所属省份': 'N/A',
            '所属城市': 'N/A',
            '所属区县': 'N/A',
            '所属行业': 'N/A',
            '一级行业分类': 'N/A',
            '二级行业分类': 'N/A',
            '三级行业分类': 'N/A',
            '经度84': centroid.x,
            '纬度84': centroid.y,
            '注册资本': np.nan,
            '实缴资本': np.nan,
            'land_id': land['land_id'],
            'geometry': centroid
        }
        virtual_entries.append(virtual_entry)
    
    # 合并到原企业数据
    virtual_gdf = gpd.GeoDataFrame(virtual_entries, geometry='geometry', crs=companies.crs)
    return pd.concat([companies, virtual_gdf], ignore_index=True)

# ------------------------------
# 分配碳排放量
# ------------------------------
def allocate_emissions(companies, land_gdf):
    """
    严格遵循排放分配规则：
    1. 一个企业：分配全部排放量
    2. 多个企业：
        a) 所有企业都有实缴资本：按实缴资本分配
        b) 存在无实缴资本的企业：按注册资本分配
        c) 有企业双缺：用最小资本值填充后再分配
        d) 全部双缺：平均分配
    """
    # 准备数据
    companies = companies.copy()
    companies['tCO2'] = np.nan
    
    # 解析资本
    companies['注册资本_parsed'] = companies['注册资本'].apply(parse_capital)
    companies['实缴资本_parsed'] = companies['实缴资本'].apply(parse_capital)
    
    land_gdf = land_gdf.copy()
    land_index = land_gdf.set_index('land_id')
    
    # 按地块分组处理
    for land_id, group in companies.groupby('land_id'):
        # 获取该地块的总排放量
        total_emission = land_index.loc[land_id, 'tCO2']
        
        # 该地块的企业数量
        n = len(group)
        
        # Case 1: 只有一个企业
        if n == 1:
            companies.loc[group.index, 'tCO2'] = total_emission
            continue
        
        # Case 2: 多个企业
        # 检查实缴资本情况
        all_have_paid = group['实缴资本_parsed'].notna().all()
        
        if all_have_paid:
            # 规则2a: 所有企业都有实缴资本 -> 按实缴资本分配
            factors = group['实缴资本_parsed'].values
        else:
            # 规则2b: 存在无实缴资本的企业 -> 按注册资本分配
            factors = group['注册资本_parsed'].values
            
            # 规则2c: 检查是否有企业双缺（实缴和注册都缺失）
            if np.isnan(factors).any():
                # 获取非空最小资本值
                min_cap = group.loc[group['注册资本_parsed'].notna(), '注册资本_parsed'].min()
                
                # 如果所有企业都双缺（min_cap为NaN）
                if np.isnan(min_cap):
                    # 规则2d: 全部双缺 -> 平均分配
                    companies.loc[group.index, 'tCO2'] = total_emission / n
                    continue
                else:
                    # 规则2c: 用最小资本值填充双缺企业
                    factors = np.where(np.isnan(factors), min_cap, factors)
        
        # 计算权重
        total_weight = np.sum(factors)
        
        if total_weight == 0:
            # 总权重为0：平均分配
            companies.loc[group.index, 'tCO2'] = total_emission / n
        else:
            # 按权重分配
            allocations = total_emission * (factors / total_weight)
            companies.loc[group.index, 'tCO2'] = allocations
    
    return companies

# ------------------------------
# 主流程（优化版）
# ------------------------------
def main():    
    # 1. 读取工业地块数据
    print("步骤1: 读取工业地块数据...")
    land_gdf = gpd.read_file(r"D:\SSD\CODES\CEMIS\Beijing-GHG-points\IndustrialEnergy_GHG_landuse_2021.shp")
    
    # 转换坐标系
    if land_gdf.crs != "EPSG:32650":
        land_gdf = land_gdf.to_crs("EPSG:32650")
    
    # 2. 读取企业信息并去重
    print("步骤2: 读取并预处理企业数据...")
    # 定义所有可能的空值表示
    na_values = ["\\N", "NULL", "null", "NA", "N/A", "", "NaN", "nan", "None", "none"]
    
    # 读取CSV，将所有可能的空值转换为NaN
    companies_df = pd.read_csv(
        os.path.join(config.DATA_STORE_ROOT_DIR, "Data", "Building", "beijing", "beijing_industrial_products.csv"),
        na_values=na_values,
        keep_default_na=True  # 包含pandas默认的NaN值
    )

    # 只处理经纬度重合的企业点
    print("去重处理中...")
    dedup_df = remove_duplicates(companies_df)
    print(f"原始企业数: {len(companies_df)}, 去重后: {len(dedup_df)}")
    
    # 创建GeoDataFrame
    gdf = gpd.GeoDataFrame(
        dedup_df,
        geometry=gpd.points_from_xy(dedup_df['经度84'], dedup_df['纬度84']),
        crs="EPSG:4326"
    )
    companies_gdf = gdf.to_crs(land_gdf.crs)
    
    # 3. 空间匹配
    print("步骤3: 空间匹配企业到地块...")
    matched_gdf, land_gdf = spatial_match(companies_gdf, land_gdf, 50)
    
    # 4. 处理未匹配地块
    print("步骤4: 处理未匹配地块...")
    all_companies = create_virtual_enterprises(matched_gdf, land_gdf)
    print(f"处理后总企业数: {len(all_companies)}")
    
    # 5. 碳排放量分配
    print("步骤5: 分配碳排放量...")
    final_companies = allocate_emissions(all_companies, land_gdf)
    
    # 6. 保存结果
    print("步骤6: 保存结果...")
    final_companies = final_companies.to_crs("EPSG:4326")
    final_companies['经度84'] = final_companies.geometry.x
    final_companies['纬度84'] = final_companies.geometry.y
    
    # 选择输出列
    output_cols = [
        "企业名称", "企业类型", "经营状态", "注册资本","实缴资本","所属省份", "所属城市", 
        "所属区县", "所属行业", "一级行业分类", "二级行业分类", 
        "三级行业分类", "经度84", "纬度84", "tCO2"
    ]
    
    # 保存
    final_companies[output_cols].to_csv(
        os.path.join(config.DATA_STORE_ROOT_DIR, "SSD", "CODES", "CEMIS", "Beijing-GHG-points", "IndustrialEnergy_GHG_scope1_2021.csv"), 
        index=False,
        encoding='utf-8-sig'
    )
    
    print("处理完成！结果已保存至 IndustrialEnergy_GHG_scope1_2021.csv")

if __name__ == "__main__":
    main()