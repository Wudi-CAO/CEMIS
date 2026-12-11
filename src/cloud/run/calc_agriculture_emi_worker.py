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

# Import agriculture department calculation module
from services.calc.emi.agriculture_GHG_space import run_agriculture_case, run_agriculture_ghg_calc

TOPIC_RUN_EMI_AGRICULTURE = "emi_agriculture_calc_job"

client = get_mq_client()
rmtlog = RemoteLogger()


def _load_json_or_value(value):
    """Parse JSON strings or files when configuration values arrive as text."""
    if not isinstance(value, str):
        return value

    candidate = value.strip()
    if not candidate:
        return value

    if os.path.isfile(candidate):
        with open(candidate, "r", encoding="utf-8") as fp:
            return json.load(fp)

    try:
        return json.loads(candidate)
    except json.JSONDecodeError:
        return value


def _resolve_optional_float(payload, field_name):
    resolved = _load_json_or_value(payload)
    if resolved is None or resolved == "":
        return None

    if isinstance(resolved, (int, float)):
        return float(resolved)

    if isinstance(resolved, str):
        try:
            return float(resolved)
        except ValueError as exc:
            raise ValueError(f"Field '{field_name}' must be numeric") from exc

    raise ValueError(f"Field '{field_name}' must be numeric, got {type(resolved).__name__}")


############################################################
# Task processing functions

def run_emi_agriculture_handler(topic: str, content: str):
    global client

    job_id = content.get("jobid", None)
    remote = None

    try:
        if job_id is None:
            raise Exception("Task data missing jobid field")

        rmtlog.print(
            job_id, f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] Received agriculture department emission calculation task"
        )
        rmtlog.print(
            job_id, f"Task details: {json.dumps(content, indent=2, ensure_ascii=False)}"
        )

        rmtlog.print(job_id, f"Start processing task ID: {job_id}")

        remote = get_api_client()
        remote.put(apipath="/computing/task", data={"id": job_id, "Execution Status": "In Progress"})

        # Get input and output paths
        emission_payload = content.get("emission_agriculture")
        if emission_payload is None:
            emission_payload = content.get("total_annual_agriculture")

        emission_agriculture = _resolve_optional_float(emission_payload, "emission_agriculture")
        fuel_file = content.get("fuel_file")
        city_admin_file = content.get("city_admin_file") or content.get("beijing_admin_file")
        input_landuse_file = content.get("input_landuse_file", "")
        output_file = content.get("output_file", "")        
        # Execute agriculture department calculation
        if fuel_file and emission_agriculture is None:
            run_agriculture_case(fuel_file, input_landuse_file, output_file, city_admin_file)
        elif not fuel_file and emission_agriculture is not None and city_admin_file:
            run_agriculture_ghg_calc(emission_agriculture, city_admin_file, input_landuse_file, output_file)
        else:
            raise ValueError("Supply a fuel file, or an explicit total with a city boundary")
        rmtlog.print(job_id, f"Agriculture department emission calculation processing completed")

        remote.put(
            apipath="/computing/task",
            data={
                "id": job_id,
                "Execution Status": "Completed",
                "Execution Result": f"Agriculture department emission calculation task ID {job_id} processed successfully",
            },
        )

        rmtlog.print(job_id, f"Task ID {job_id} processing completed")

    except Exception as e:
        traceback.print_exc()
        rmtlog.print(job_id, f"Error processing task: {e}")
        if remote is not None:
            remote.put(
                apipath="/computing/task",
                data={
                    "id": job_id,
                    "Execution Status": "Failed",
                    "Execution Result": f"Agriculture department emission calculation task ID {job_id} failed to run",
                },
            )
    finally:
        client.ack(TOPIC_RUN_EMI_AGRICULTURE)


############################################################
# Main program

def main():
    # -------------------------------------------------------------------
    # Subscribe to "TOPIC_RUN_EMI_AGRICULTURE" topic
    if not client.subscribe(TOPIC_RUN_EMI_AGRICULTURE, run_emi_agriculture_handler):
        print(f"Failed to subscribe to topic '{TOPIC_RUN_EMI_AGRICULTURE}'")
        client.disconnect()
        return 1
    print(f"Successfully subscribed to topic: {TOPIC_RUN_EMI_AGRICULTURE}")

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
