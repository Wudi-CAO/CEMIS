#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Carbon and Environmental Modeling and Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

import geopandas as gpd
import os
import sys

# 添加项目路径到系统路径中
sys.path.append(os.path.join(os.path.dirname(__file__), '..', '..'))
import config

def allocate_agricultural_emissions():
    """
    执行农业碳排放空间分配的主函数
    优化坐标系处理：
    1. 分析计算使用UTM投影确保精度
    2. 输入输出保持WGS84经纬度坐标
    3. 减少不必要的坐标转换提升性能
    4. 输出矢量文件包含面积权重字段
    
    步骤说明：
    1. 读取北京市行政区划矢量文件
    2. 读取土地利用栅格数据
    3. 将栅格数据转换为矢量多边形
    4. 空间叠加计算各行政区内的农用地分布
    5. 根据农用地面积分配碳排放量
    6. 保存结果到新形状文件
    """
    
    # 输入输出文件路径
    beijing_admin_file = os.path.join(config.DATA_STORE_ROOT_DIR, "Map", "map_china", "China_shp_lqy", "province.shp")
    input_landuse_file = os.path.join(config.DATA_STORE_ROOT_DIR, "LandUse", "CULU-2016_2022_10m", "land use", "culu2020", "culu2020", "Northern China2020.shp")
    output_file = os.path.join(config.DATA_STORE_ROOT_DIR, "SSD", "CODES", "CEMIS", "Beijing-GHG-agriculture", "agriculture_GHG_scope1.shp")
    
    # 2021年总碳排放量（万tCO2）- 北京市
    total_emission = 14.626  
    # 最终结果坐标系（WGS 84）
    OUTPUT_CRS = "EPSG:4326"
    
    try:
        # 步骤1: 读取北京市行政区划数据
        print("读取北京市行政区划数据...")
        beijing_admin = gpd.read_file(beijing_admin_file)
        
        # 步骤2: 提取北京市边界范围并转换到UTM投影
        print("提取北京市边界范围...")
        beijing_mask = beijing_admin["省"] == "北京市"
        beijing_gdf = beijing_admin[beijing_mask].copy()
        
        # 验证是否找到北京市边界
        if len(beijing_gdf) == 0:
            raise ValueError("未找到北京市行政区域")
        
        # 转换到投影
        if beijing_gdf is None:
            beijing_gdf = beijing_gdf.set_crs("EPSG:4326")
        elif beijing_gdf.crs != "EPSG:4326":
            print(f"转换行政边界数据CRS: {beijing_gdf.crs} → EPSG:4326")
            beijing_gdf = beijing_gdf.to_crs("EPSG:4326")
                
        beijing_geom = beijing_gdf.geometry.union_all()
        
        # 步骤3: 读取土地利用数据并转换到相同UTM投影
        print("读取土地利用数据...")
        landuse_gdf = gpd.read_file(input_landuse_file)

        if landuse_gdf.crs is None:
            landuse_gdf = landuse_gdf.set_crs("EPSG:4326")
        elif landuse_gdf.crs != "EPSG:4326":
            print(f"转换土地数据CRS: {landuse_gdf.crs} → EPSG:4326")
            landuse_gdf = landuse_gdf.to_crs("EPSG:4326")
        
        # 步骤4: 提取北京范围内的农业用地要素 (gridcode=3)
        print("提取北京范围内的农业用地要素...")
        # 空间筛选：选择在北京行政边界内的要素
        within_mask = landuse_gdf.geometry.within(beijing_geom)
        agri_mask = (landuse_gdf["gridcode"] == 3) & within_mask
        agri_gdf = landuse_gdf[agri_mask].copy()
        
        # 验证是否找到农业用地
        if len(agri_gdf) == 0:
            raise ValueError("未找到北京行政区域内的农业用地要素(gridcode=3)")
        
        # 计算总面积
        total_area = agri_gdf['area'].sum()
        
        # 添加面积比例列（分配因子）
        agri_gdf['area_ratio'] = agri_gdf['area'] / total_area
        
        # 步骤6: 分配碳排放量
        print("分配碳排放量...")
        # 将万tCO2 转换为 tCO2 
        total_emission_t = total_emission * 10000
        
        # 计算每个多边形的排放量(kg)
        agri_gdf['tCO2'] = agri_gdf['area_ratio'] * total_emission_t

        
        # 步骤7: 转换坐标系到WGS 84 (EPSG:4326)
        print(f"转换结果到目标坐标系({OUTPUT_CRS})...")
        final_gdf = agri_gdf.to_crs(OUTPUT_CRS)
        
        # 步骤8: 保存结果（WGS84坐标系）
        print("保存结果...")
        # 移除中间计算结果列
        final_gdf = final_gdf.drop(columns=['gridcode', 'area_ratio'])
        final_gdf.to_file(output_file, encoding='utf-8')
        
        # 打印摘要统计信息
        print("\n" + "="*40)
        print("分配结果摘要")
        print("="*40)
        print(f"北京市范围内农业用地要素数量: {len(final_gdf)}")
        print(f"北京市农业用地总面积: {total_area:,.3f} 平方米")
        print(f"总分配排放量: {total_emission_t:,.3f} tCO2")
        print(f"平均排放密度: {total_emission_t * 1000 / total_area:,.3f} kg/m²")
        print(f"最小排放量: {agri_gdf['tCO2'].min():.3f} t")
        print(f"最大排放量: {agri_gdf['tCO2'].max():.3f} t")
        print(f"成功保存结果至: {os.path.abspath(output_file)}")
        print("-"*40)
        
    except Exception as e:
        print(f"处理过程中发生错误: {str(e)}")
        raise

if __name__ == "__main__":
    allocate_agricultural_emissions()