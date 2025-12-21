"""
Project: CEMIS (Carbon and Environmental Modeling and Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

#!/usr/bin/env python3
# -*- coding: utf-8 -*-


import sys
import time
import json
import os
import traceback

from utils.job import RemoteJob, JobStatus
import config


TOPIC_RUN_EMI_ROAD = "emi_road_calc_job"
TOPIC_RUN_MOVES = "moves_exec_job"
TOPIC_PREPARE_MOVES = "moves_prepare_job"


def prepare_moves_job():
    job = RemoteJob(job_service_name=TOPIC_PREPARE_MOVES)

    job.set_parameter({
        "speed_adjustment" : {
            11: 0.8,  # Motorcycle
            21: 1.0,  # Small passenger car
            32: 0.85, # Light-duty truck
            41: 0.9,  # Medium passenger car
            42: 0.85, # Large passenger car
            52: 0.75, # Medium truck
            62: 0.7,  # Heavy-duty truck
        }
    })

    jobid = job.create()
    print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] Remote job [MOVEs preprocessing] created, Job ID: {jobid}")

    status = job.execute()    
    if status == JobStatus.COMPLETED:
        print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] Remote job [MOVEs preprocessing] completed successfully, Job ID: {jobid}")
    else:
        raise Exception(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] Remote job [MOVEs preprocessing] failed, Job ID: {jobid}")


def exec_moves_job():
    job = RemoteJob(job_service_name=TOPIC_RUN_MOVES)

    jobid = job.create()
    print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] Remote job [MOVEs simulation] created, Job ID: {jobid}")

    status = job.execute()
    if status == JobStatus.COMPLETED:
        print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] Remote job [MOVEs simulation] completed successfully, Job ID: {jobid}")
    else:
        raise Exception(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] Remote job [MOVEs simulation] failed, Job ID: {jobid}")

def calc_road_emi_job():
    job = RemoteJob(job_service_name=TOPIC_RUN_EMI_ROAD)

    jobid = job.create()
    print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] Remote job [Road emission calculation] created, Job ID: {jobid}")

    status = job.execute()
    if status == JobStatus.COMPLETED:
        print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] Remote job [Road emission calculation] completed successfully, Job ID: {jobid}")
    else:
        raise Exception(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] Remote job [Road emission calculation] failed, Job ID: {jobid}")
    
    # TODO: Get results and push to data center


def get_emi_result():
    ...
        


def calc_road_emi(city: str="110000"):
    try:
        prepare_moves_job()
        exec_moves_job()
        calc_road_emi_job()

        print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] Road emission calculation completed, City: {city}")
        
    except Exception as e:
        print(f"Unexpected error occurred: ")
        traceback.print_exc()
        return 1

    return 0