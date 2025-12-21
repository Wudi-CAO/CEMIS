#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Carbon and Environmental Modeling and Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

# -*- coding: utf-8 -*-
"""
Based on area, lighting, and population distribution
"""

import geopandas as gpd
import time
import pandas as pd
import numpy as np

def normalize_column(series):
    """列数据归一化处理（min-max归一化）"""
    if series.max() == series.min():
        # 防止除零错误
        return pd.Series(np.ones(len(series)) / len(series), index=series.index)
    return (series - series.min()) / (series.max() - series.min())

def apply_large_building_adjustment(row, area_col, base_col='floor_area'):
    """
    应用大型建筑特殊规则
    row: 单行建筑数据
    area_col: 要使用的面积列
    base_col: 基底面积列（用于判断大型建筑）
    """
    if row[base_col] > 10000:  # 判断基底面积是否大于10000 m²
        return 1000  # 使用1000 m²作为分配面积
    return row[area_col]

def assign_emissions(input_path, output_path):
    """
    分配碳排放到建筑物
    """
    print("="*50)
    print("建筑碳排放分配系统（面积+夜间灯光+人口因子）")
    print("="*50)
    
    # 1. 加载建筑数据
    print("加载建筑数据...")
    try:
        buildings = gpd.read_file(input_path)
        print(f"成功加载! 建筑数量: {len(buildings)}")
        
        # 确保有必要的列
        required_cols = ['floor_area', 'all_area', 'bld_type', 'DN', 'Pop']
        missing_cols = [col for col in required_cols if col not in buildings.columns]
        if missing_cols:
            print(f"错误: 缺少以下必要列: {', '.join(missing_cols)}")
            return
    except Exception as e:
        print(f"加载失败: {e}")
        return
    
    # 处理缺失值
    buildings['DN'] = buildings['DN'].fillna(0)
    buildings['Pop'] = buildings['Pop'].fillna(0)
    buildings['floor_area'] = buildings['floor_area'].fillna(0)
    buildings['all_area'] = buildings['all_area'].fillna(0)
    
    # 2. 初始化排放总量 (单位: 万tCO2)
    EMISSION_RESIDENTIAL = 449.311  # 2021年住宅相关排放总量
    EMISSION_COMMERCIAL = 133.902   # 商业相关排放总量
    EMISSION_PUBLIC = 611.579       # 公共相关排放总量
    
    # 转换因子: 万tCO2 -> tCO2
    conversion_factor = 1e4
    
    # 3. 识别不同类别的建筑
    print("\n识别建筑类型...")
    
    # 住宅相关建筑
    res_related = buildings['bld_type'].isin(['住宅', '商住混合', '住公混合'])
    res_count = res_related.sum()
    print(f"住宅相关建筑数量: {res_count}")
    
    # 商业相关建筑
    com_related = buildings['bld_type'].isin(['商业', '商住混合', '商公混合'])
    com_count = com_related.sum()
    print(f"商业相关建筑数量: {com_count}")
    
    # 公共相关建筑
    pub_related = buildings['bld_type'].isin(['公共', '住公混合', '商公混合'])
    pub_count = pub_related.sum()
    print(f"公共相关建筑数量: {pub_count}")
    
    # 其他建筑
    other_related = buildings['bld_type'].isin(['其他', '未分类']) 
    other_count = other_related.sum()
    print(f"其他类型建筑数量: {other_count}")
    
    # 4. 双因子排放分配
    print("\n进行多因子排放分配...")
    
    # 初始化排放列
    buildings['tCO2'] = 0.0
    
    # 辅助函数：分配特定类别的排放
    def assign_emission_by_category(related_mask, area_col, emission_total):
        """
        双因子分配排放量
        related_mask: 布尔掩码，指示相关建筑
        area_col: 用于分配的面积列
        emission_total: 该类别的排放总量(万吨CO2)
        """
        if not any(related_mask):
            return
        
        # 筛选相关建筑
        cat_buildings = buildings[related_mask].copy()
        
        # 应用大型建筑特殊规则
        cat_buildings['adjusted_area'] = cat_buildings.apply(
            lambda row: apply_large_building_adjustment(row, area_col), 
            axis=1
        )
        
        # 归一化处理
        cat_buildings['area_norm'] = normalize_column(cat_buildings['adjusted_area'])
        cat_buildings['DN_norm'] = normalize_column(cat_buildings['DN'])
        cat_buildings['Pop_norm'] = normalize_column(cat_buildings['Pop'])
        
        # 计算双因子权重（面积+夜间灯光）
        cat_buildings['weight'] = cat_buildings['area_norm'] + cat_buildings['DN_norm'] + cat_buildings['Pop_norm']
        
        # 处理零权重（防止除零错误）
        total_weight = cat_buildings['weight'].sum()
        if total_weight <= 0:
            # 如果权重为零则使用面积分配作为后备方案
            print("使用面积分配")
            cat_buildings['weight'] = cat_buildings['adjusted_area'] / cat_buildings['adjusted_area'].sum()
        else:
            print("使用面积、夜间灯光、人口分配")
            cat_buildings['weight'] = cat_buildings['weight'] / total_weight
        
        # 计算并分配排放量
        emission_tco2 = emission_total * conversion_factor
        cat_buildings['cat_emission'] = emission_tco2 * cat_buildings['weight']
        
        # 将结果回填到原始数据
        buildings.loc[related_mask, 'tCO2'] += cat_buildings['cat_emission']
    
    # 分配住宅相关排放
    assign_emission_by_category(res_related, 'all_area', EMISSION_RESIDENTIAL)
    
    # 分配商业相关排放
    assign_emission_by_category(com_related, 'floor_area', EMISSION_COMMERCIAL)
    
    # 分配公共相关排放
    assign_emission_by_category(pub_related, 'floor_area', EMISSION_PUBLIC)
    
    # 设置其他建筑排放为0
    buildings.loc[other_related, 'tCO2'] = 0
    
    # 四舍五入并格式化
    buildings['tCO2'] = buildings['tCO2'].round(5)
    
    # 5. 计算和验证排放分配
    print("\n排放分配结果核验...")
  
    # 计算总分配量
    total_assigned = buildings['tCO2'].sum() / conversion_factor
    total_orig = EMISSION_RESIDENTIAL + EMISSION_COMMERCIAL + EMISSION_PUBLIC
    
    print(f"总分配量: {total_assigned:.3f} 万吨CO2 (原总量: {total_orig} 万吨CO2)")
    
    # 6. 保存结果
    print(f"\n保存结果到: {output_path}")
    try:
        buildings.to_file(output_path)
        print("保存成功!")
    except Exception as e:
        print(f"保存失败: {e}")
        # 尝试保存为其他格式
        try:
            alt_path = output_path.replace(".shp", ".geojson")
            print(f"尝试保存为GeoJSON格式: {alt_path}")
            buildings.to_file(alt_path, driver="GeoJSON")
            print("保存成功!")
        except Exception as e:
            print(f"GeoJSON保存失败: {e}")
    
# 主程序
if __name__ == "__main__":
    start_time = time.time()
    
    # 文件路径设置
    INPUT_PATH = "D:/SSD/CODES/CEMIS/Beijing-GHG-buildings/Buildings_map/buildings_classified_DN_Pop.shp"
    OUTPUT_PATH = "D:/SSD/CODES/CEMIS/Beijing-GHG-buildings/Buildings_map/buildings_GHG_scope1_2021.shp"
    
    # 执行排放分配
    assign_emissions(INPUT_PATH, OUTPUT_PATH)
    
    # 计算总耗时
    elapsed = time.time() - start_time
    print(f"\n总耗时: {elapsed:.2f}秒")