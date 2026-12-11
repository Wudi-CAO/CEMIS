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

# Import heating department calculation module
from services.calc.emi.heating_GHG import run_heating_ghg_calc

TOPIC_RUN_EMI_HEATING = "emi_heating_calc_job"

client = get_mq_client()
rmtlog = RemoteLogger()


def _load_json_or_value(value):
    """Parse JSON or file content when values arrive as strings."""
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

def run_emi_heating_handler(topic: str, content: str):
    global client

    job_id = content.get("jobid", None)

    try:
        if job_id is None:
            raise Exception("Task data missing jobid field")

        rmtlog.print(
            job_id, f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] Received heating department emission calculation task"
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
        fuel_file = content.get("fuel_file") or None
        emission_heating = _resolve_optional_float(content.get("emission_heating"), "emission_heating")
        if emission_heating is None:
            emission_heating = _resolve_optional_float(
                content.get("total_heating_emission"),
                "total_heating_emission",
            )

        # Execute heating department calculation
        run_heating_ghg_calc(
            input_file,
            output_file,
            emission_heating=emission_heating,
            fuel_file=fuel_file,
        )
        rmtlog.print(job_id, f"Heating department emission calculation processing completed")

        remote.put(
            apipath="/computing/task",
            data={
                "id": job_id,
                "Execution Status": "Completed",
                "Execution Result": f"Heating department emission calculation task ID {job_id} processed successfully",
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
                "Execution Result": f"Heating department emission calculation task ID {job_id} failed to run",
            },
        )
    finally:
        client.ack(TOPIC_RUN_EMI_HEATING)


############################################################
# Main program

def main():
    # -------------------------------------------------------------------
    # Subscribe to "TOPIC_RUN_EMI_HEATING" topic
    if not client.subscribe(TOPIC_RUN_EMI_HEATING, run_emi_heating_handler):
        print(f"Failed to subscribe to topic '{TOPIC_RUN_EMI_HEATING}'")
        client.disconnect()
        return 1
    print(f"Successfully subscribed to topic: {TOPIC_RUN_EMI_HEATING}")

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
