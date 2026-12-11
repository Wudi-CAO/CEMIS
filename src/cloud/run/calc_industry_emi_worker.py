#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Community Emission Modeling Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

import sys
import time
import json
import os
import traceback

sys.path.insert(
    0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
)

from utils.remote import get_api_client, get_mq_client
from utils.logger import RemoteLogger, LoggerLevel

# Import industry department calculation module
from services.calc.emi.industry_GHG_space import run_industry_ghg_calc
from services.calc.emi.industrial_energy_GHG import run_industrial_energy

TOPIC_RUN_EMI_INDUSTRY = "emi_industry_calc_job"

client = get_mq_client()
rmtlog = RemoteLogger()


############################################################
# Task processing functions

def run_emi_industry_handler(topic: str, content: str):
    global client

    job_id = content.get("jobid", None)

    try:
        if job_id is None:
            raise Exception("Task data missing jobid field")

        rmtlog.print(
            job_id, f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] Received industry department emission calculation task"
        )
        rmtlog.print(
            job_id, f"Task details: {json.dumps(content, indent=2, ensure_ascii=False)}"
        )

        rmtlog.print(job_id, f"Start processing task ID: {job_id}")

        remote = get_api_client()
        remote.put(apipath="/computing/task", data={"id": job_id, "Execution Status": "In Progress"})

        # Get input and output paths
        companies_file = content.get("companies_file", "")
        landuse_file = content.get("landuse_file") or content.get("land_file", "")
        output_file = content.get("output_file", "")

        # Execute industry department calculation
        fuel_file = content.get("fuel_file")
        if fuel_file:
            run_industrial_energy(fuel_file, landuse_file, companies_file, output_file)
        elif not run_industry_ghg_calc(companies_file, landuse_file, output_file):
            raise RuntimeError("Industrial spatial allocation failed")
        rmtlog.print(job_id, f"Industry department emission calculation processing completed")

        remote.put(
            apipath="/computing/task",
            data={
                "id": job_id,
                "Execution Status": "Completed",
                "Execution Result": f"Industry department emission calculation task ID {job_id} processed successfully",
            },
        )

        rmtlog.print(job_id, f"Task ID {job_id} processing completed")

    except Exception as e:
        traceback.print_exc()
        rmtlog.print(job_id, f"Error processing task: {e}")
        remote.put(
            apipath="/computing/task",
            data={
                "id": job_id,
                "Execution Status": "Failed",
                "Execution Result": f"Industry department emission calculation task ID {job_id} failed to run",
            },
        )
    finally:
        client.ack(TOPIC_RUN_EMI_INDUSTRY)


############################################################
# Main program

def main():
    # -------------------------------------------------------------------
    # Subscribe to "TOPIC_RUN_EMI_INDUSTRY" topic
    if not client.subscribe(TOPIC_RUN_EMI_INDUSTRY, run_emi_industry_handler):
        print(f"Failed to subscribe to topic '{TOPIC_RUN_EMI_INDUSTRY}'")
        client.disconnect()
        return 1
    print(f"Successfully subscribed to topic: {TOPIC_RUN_EMI_INDUSTRY}")

    try:
        print("Waiting for task allocation... (Press Ctrl+C to exit)")
        # Keep running to receive messages
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\nDisconnecting...")
        client.disconnect()
        print("Disconnected")
    except Exception as e:
        traceback.print_exc()
        print(f"Unexpected error occurred: {e}")
        client.disconnect()
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
