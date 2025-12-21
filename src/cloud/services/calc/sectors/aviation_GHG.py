#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Carbon and Environmental Modeling and Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

import pandas as pd
import numpy as np
import os
import sys

# 添加项目路径到系统路径中
sys.path.append(os.path.join(os.path.dirname(__file__), '..', '..'))
import config

# 文件路径设置
INPUT_PATH = os.path.join(config.DATA_STORE_ROOT_DIR, "Data", "Aviation", "aircraft_and_ fuel_ flow.csv")
OUTPUT_PATH = os.path.join(config.DATA_STORE_ROOT_DIR, "Data", "Aviation", "airport_emissions.csv")

# 排放因子
EI_CO2 = 3.15  # kg/kg

# 飞行阶段持续时间(秒)
times = {
    'T/O': 42,     # 起飞
    'C/O': 132,    # 爬升
    'App': 240,    # 进近
    'Idle': 1560   # 滑行
}

# 2021年各月起降架次
airport_flights = {
    "2021_Capital": {
        'Jan': 19675,
        'Feb': 17240,
        'Mar': 30807,
        'Apr': 31979,
        'May': 32068,
        'Jun': 27328,
        'Jul': 29155,
        'Aug': 18763,
        'Sept': 28285,
        'Oct': 28285,
        'Nov': 17068,
        'Dec': 23111
    },
    "2021_Daxing": {
        'Jan': 11159,
        'Feb': 9391,
        'Mar': 21884,
        'Apr': 25420,
        'May': 24174,
        'Jun': 20116,
        'Jul': 21565,
        'Aug': 12058,
        'Sept': 19797,
        'Oct': 20580,
        'Nov': 9449,
        'Dec': 15333
    }
}

# 读取飞机和燃油流量数据
try:
    # 使用Pandas读取CSV文件
    df_aircraft = pd.read_csv(INPUT_PATH)
    
    # 移除汇总行
    df_aircraft = df_aircraft[df_aircraft['aircraft'] != 'sum']
    
    # 替换空字符串为NaN，然后用0填充
    fuel_columns = ['Fuel Flow T/O(kg/s)', 'Fuel Flow C/O(kg/s)', 
                    'Fuel Flow App(kg/s)', 'Fuel Flow Idle(kg/s)']
    df_aircraft[fuel_columns] = df_aircraft[fuel_columns].replace('', np.nan).fillna(0).astype(float)
    
except Exception as e:
    print(f"读取数据文件时出错: {str(e)}")
    exit(1)

# 计算每个阶段的排放量函数
def calculate_emission(row, stage, total_flights):
    """
    计算单个机型在某个阶段的碳排放量
    stage: 'T/O'、'C/O'、'App'或'Idle'
    total_flights: 该月总架次
    """
    # 计算该机型的实际架次数
    ac_flights = row['proportion'] * total_flights
    
    # 滑行阶段只用1台发动机，其他阶段用全部发动机
    engine_count = 1 if stage == 'Idle' else row['Engine number']
    
    # 获取燃油流量
    fuel_col = f'Fuel Flow {stage}(kg/s)'
    fuel_flow = row.get(fuel_col, 0)
    
    # 计算排放量
    emission_kg = EI_CO2 * fuel_flow * engine_count * times[stage] * ac_flights
    
    return emission_kg

# 存储所有结果的列表
all_results = []

# 遍历两个机场
for airport_name, monthly_data in airport_flights.items():
    print(f"\n开始计算{airport_name}的碳排放...")
    
    # 为该机场创建空结果列表
    airport_results = []
    
    # 遍历该机场的所有月份
    for month, total_flights in monthly_data.items():
        # 计算各阶段排放量
        emission_to = 0
        emission_co = 0
        emission_app = 0
        emission_idle = 0
        
        # 遍历所有机型计算排放
        for _, row in df_aircraft.iterrows():
            try:
                emission_to += calculate_emission(row, 'T/O', total_flights)
                emission_co += calculate_emission(row, 'C/O', total_flights)
                emission_app += calculate_emission(row, 'App', total_flights)
                emission_idle += calculate_emission(row, 'Idle', total_flights)
            except Exception as e:
                print(f"处理机型 {row['aircraft']} 时出错: {str(e)}")
                continue
        
        # 总排放量
        total_emission = emission_to + emission_co + emission_app + emission_idle
        
        # 转换为吨(除以1000)
        emission_to_t = emission_to / 1000
        emission_co_t = emission_co / 1000
        emission_app_t = emission_app / 1000
        emission_idle_t = emission_idle / 1000
        total_emission_t = total_emission / 1000
        
        # 存储结果(单位为吨)
        airport_results.append({
            'Airport': airport_name,
            'Month': month,
            'Flights': total_flights,
            'Emission T/O(t)': emission_to_t,
            'Emission C/O(t)': emission_co_t,
            'Emission App(t)': emission_app_t,
            'Emission Idle(t)': emission_idle_t,
            'Total Emissions(t)': total_emission_t
        })
    
    # 添加全年汇总行
    airport_df = pd.DataFrame(airport_results)
    
    # 计算全年汇总数据
    all_month_row = {
        'Airport': airport_name,
        'Month': 'All_month',
        'Flights': airport_df['Flights'].sum(),
        'Emission T/O(t)': airport_df['Emission T/O(t)'].sum(),
        'Emission C/O(t)': airport_df['Emission C/O(t)'].sum(),
        'Emission App(t)': airport_df['Emission App(t)'].sum(),
        'Emission Idle(t)': airport_df['Emission Idle(t)'].sum(),
        'Total Emissions(t)': airport_df['Total Emissions(t)'].sum()
    }
    
    # 将汇总行添加到机场结果中
    airport_results.append(all_month_row)
    
    # 为该机场添加结果到总结果列表
    all_results.extend(airport_results)

# 创建所有结果的DataFrame
df_all_results = pd.DataFrame(all_results)

# 打印所有月份的总排放量
print("\n" + "=" * 60)
print("各机场每月总排放量(吨):")
print("=" * 60)
for _, row in df_all_results.iterrows():
    month_label = row['Month'] if row['Month'] != 'All_month' else '全年汇总'
    print(f"{row['Airport']} - {month_label}: {row['Total Emissions(t)']:,.3f} t")
print("=" * 60)

# # 计算全部机场的总排放量
# total_emission = df_all_results[df_all_results['Month'] == 'All_month']['Total Emissions(t)'].sum()
# print(f"所有机场总排放量: {total_emission:,.3f} t")
# print("=" * 80)

# 保存所有结果到CSV
df_all_results.to_csv(OUTPUT_PATH, index=False)
print(f"所有机场的碳排放核算完成，结果已保存到 {OUTPUT_PATH}")