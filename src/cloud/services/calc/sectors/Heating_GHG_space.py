#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Carbon and Environmental Modeling and Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

import pandas as pd

def normalize_column(series):
    """归一化处理列数据到[0,1]范围"""
    min_val = series.min()
    max_val = series.max()
    # 处理所有值相同的情况
    if min_val == max_val:
        return series * 0 + 0.5
    return (series - min_val) / (max_val - min_val)

# 1. 读取数据
df = pd.read_csv(r"D:\SSD\CODES\CEMIS\Beijing-GHG-points\heating_representative_areas.csv")

# 2. 归一化处理土地面积\夜间灯光值\Population
df['area_norm'] = normalize_column(df['REPRESENTATIVE_AREA'])
df['DN_norm'] = normalize_column(df['REPRESENTATIVE_DN'])
df['Pop_norm'] = normalize_column(df['REPRESENTATIVE_Pop'])

# 3. 计算分配比例系数（归一化值相加）
df['weight'] = df['area_norm'] + df['DN_norm'] + df['Pop_norm']

# 4. 分配碳排放总量 
TOTAL_EMISSION = 1314.936 * 10000  # 万tCO2转化为tCO2

# 计算每个地块的碳排放量
total_weight = df['weight'].sum()
df['tCO2'] = df['weight'] / total_weight * TOTAL_EMISSION

# 5. 保存结果到新的Shapefile
df.to_csv(r"D:\SSD\CODES\CEMIS\Beijing-GHG-points\Heating_GHG_scope1_2021.csv", encoding='utf-8')

print("碳排放分配完成，结果已保存到 Heating_GHG_scope1_2021.csv")