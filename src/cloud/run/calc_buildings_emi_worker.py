#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Carbon and Environmental Modeling and Information System)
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

# Import buildings department calculation module
from services.calc.emi.buildings_GHG_space import run_buildings_ghg_calc

TOPIC_RUN_EMI_BUILDINGS = "emi_buildings_calc_job"

client = get_mq_client()
rmtlog = RemoteLogger()


############################################################
# Task processing functions

def run_emi_buildings_handler(topic: str, content: str):
    global client

    job_id = content.get("jobid", None)

    try:
        if job_id is None:
            raise Exception("Task data missing jobid field")

        rmtlog.print(
            job_id, f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] Received buildings department emission calculation task"
        )
        rmtlog.print(
            job_id, f"Task details: {json.dumps(content, indent=2, ensure_ascii=False)}"
        )

        rmtlog.print(job_id, f"Start processing task ID: {job_id}")

        remote = get_api_client()
        remote.put(apipath="/computing/task", data={"id": job_id, "Execution Status": "In Progress"})

        # Get input and output paths
        input_file = content.get("input_file", "")
        output_file = content.get("output_file", "")

        # Execute buildings department calculation
        run_buildings_ghg_calc(input_file, output_file)
        rmtlog.print(job_id, f"Buildings department emission calculation processing completed")

        remote.put(
            apipath="/computing/task",
            data={
                "id": job_id,
                "Execution Status": "Completed",
                "Execution Result": f"Buildings department emission calculation task ID {job_id} processed successfully",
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
                "Execution Result": f"Buildings department emission calculation task ID {job_id} failed to run",
            },
        )
    finally:
        client.ack(TOPIC_RUN_EMI_BUILDINGS)


############################################################
# Main program

def main():
    # -------------------------------------------------------------------
    # Subscribe to "TOPIC_RUN_EMI_BUILDINGS" topic
    if not client.subscribe(TOPIC_RUN_EMI_BUILDINGS, run_emi_buildings_handler):
        print(f"Failed to subscribe to topic '{TOPIC_RUN_EMI_BUILDINGS}'")
        client.disconnect()
        return 1
    print(f"Successfully subscribed to topic: {TOPIC_RUN_EMI_BUILDINGS}")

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