#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Carbon and Environmental Modeling and Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

import pandas as pd
import os
import sys

# 添加项目路径到系统路径中
sys.path.append(os.path.join(os.path.dirname(__file__), '..', '..'))
import config

def calculate_ei(EF_dir, Flow_dir, output_dir):
    """计算并保存排放强度数据"""
    # 配置参数
    date_types = ['weekday', 'weekend']
    vehicle_types = ['11MC', '21LB', '32LT', '41MB', '42HB', '52MT', '62HT']
    hour_cols = [str(h) for h in range(24)] # 统一为字符串列名
    emission_cols = hour_cols + ['avg']
    
    # 读取道路信息表
    road_info_path = os.path.join(config.DATA_STORE_ROOT_DIR, "ROEdata", "post_map.csv")
    road_info = pd.read_csv(
        road_info_path, 
        usecols=['fid','x_s','y_s','x_e','y_e','road_len']   # 只读取需要的列
        ).drop_duplicates(subset='fid')  # 确保 fid 唯一
    
    for date_type in date_types:
        total_ei = pd.DataFrame()
        
        for vt in vehicle_types:
            # date_type = date_types[0]
            # vt = vehicle_types[1]
            # 构建文件路径
            EF_path = os.path.join(EF_dir, f"{date_type}_{vt}_EF_CO2.csv")
            Flow_path = os.path.join(Flow_dir, f"{date_type}_{vt}_Flow.csv")
            ei_output_path = os.path.join(output_dir, f"{date_type}_{vt}_EI_CO2.csv")  # 排放强度文件
            e_output_path = os.path.join(output_dir, f"{date_type}_{vt}_E_CO2.csv")    # 排放总量文件

            # 读取数据
            if os.path.exists(EF_path) and os.path.exists(Flow_path):
                ef_df = pd.read_csv(EF_path)
                flow_df = pd.read_csv(Flow_path)
                
                # 对齐数据
                merged = ef_df.merge(flow_df, 
                                   on=['fid', 'fclass'],
                                   suffixes=('_EF', '_Flow'),
                                   how='outer')
                
                # 计算各小时排放
                for h in hour_cols:
                    merged[h] = merged[f"{h}_EF"] * merged[f"{h}_Flow"]
                
                # 计算平均排放
                merged['avg'] = merged['avg_EF'] * merged['avg_Flow']
                
                # 整理输出格式
                result = merged[['fid', 'fclass'] + emission_cols].copy()
                result[emission_cols] = result[emission_cols].round(3)
                
                # 累加到总合
                current_ei = result.set_index(['fid', 'fclass'])
                if total_ei.empty:
                    total_ei = current_ei
                else:
                    total_ei = total_ei.add(current_ei, fill_value=0)
                
                # 合并 道路信息 列（基于 fid 列）
                result = result.merge(road_info, on='fid', how='left')    
                
                # 保存结果
                result.to_csv(ei_output_path, index=False)
                
                # 计算排放总量 (kg) = 排放强度(kg/km) * 道路长度(m) * 0.001
                e_df = result.copy()
                # 使用mul方法进行向量化计算
                e_df[emission_cols] = e_df[emission_cols].mul(e_df['road_len'], axis=0) * 0.001
                e_df[emission_cols] = e_df[emission_cols].round(3)
                
                # 保存排放总量 (kg)
                e_df.to_csv(e_output_path, index=False)
                
        total_ei = total_ei.reset_index().merge(road_info,on='fid', how='left') # 索引转换为列
        total_ei[emission_cols] = total_ei[emission_cols].round(3)
        total_ei = total_ei.sort_values('fid') 
        total_ei.to_csv(
            os.path.join(output_dir, f"{date_type}_total_EI_CO2.csv"),
            index=False
            )
        # 计算总排放量
        total_e = total_ei.copy()
        # 使用mul方法进行向量化计算
        total_e[emission_cols] = total_e[emission_cols].mul(total_e['road_len'], axis=0) * 0.001
        total_e[emission_cols] = total_e[emission_cols].round(3)
        
        total_e.to_csv(
            os.path.join(output_dir, f"{date_type}_total_E_CO2.csv"),
            index=False
            )

def calculate_annual_emissions(output_dir):
    # 定义天数常量
    WORKDAYS = 250
    WEEKEND_DAYS = 115
    
    # 读取工作日和非工作日排放数据
    df_weekday = pd.read_csv(os.path.join(output_dir,'weekday_total_E_CO2.csv'))
    df_weekend = pd.read_csv(os.path.join(output_dir,'weekend_total_E_CO2.csv'))
    
    # 计算工作日年排放量 (tCO2)
    df_weekday['tCO2'] = df_weekday['avg'] * 24 * WORKDAYS * 0.001
    
    # 计算非工作日年排放量 (tCO2)
    df_weekend['tCO2'] = df_weekend['avg'] * 24 * WEEKEND_DAYS * 0.001
    
    # 合并年排放量
    df_total = pd.merge(
        df_weekday[['fid', 'tCO2']],
        df_weekend[['fid', 'tCO2']],
        on='fid',
        suffixes=('_weekday', '_weekend')
    )
    df_total['tCO2'] = df_total['tCO2_weekday'] + df_total['tCO2_weekend']
    
    # 添加道路信息
    df_info = df_weekday[['fid', 'fclass', 'x_s', 'y_s', 'x_e', 'y_e']]
    df_result = pd.merge(df_info, df_total[['fid', 'tCO2']], on='fid')
    
    # 保存结果
    df_result.to_csv(
        os.path.join(output_dir,'Transportation_GHG_scope1_2021.csv'), 
        index=False
        )
    print("结果已保存到 Transportation_GHG_scope1_2021.csv")


if __name__ == "__main__":
    # 配置路径
    EF_dir = Flow_dir = output_dir = r"D:\MOVES\Beijing-GHG-moves\beijingdata\results"
    
    # 创建输出目录
    os.makedirs(output_dir, exist_ok=True)
    
    # 执行计算
    calculate_ei(EF_dir, Flow_dir, output_dir)
    
    # 执行函数
    calculate_annual_emissions(output_dir)
    
   