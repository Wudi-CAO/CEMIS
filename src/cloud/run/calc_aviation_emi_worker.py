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

# Import aviation department calculation module
from services.calc.emi.aviation_GHG import run_aviation_ghg_calc

TOPIC_RUN_EMI_AVIATION = "emi_aviation_calc_job"

client = get_mq_client()
rmtlog = RemoteLogger()


def _load_json_or_value(value):
    """Return parsed JSON/file content when value is a path or JSON string."""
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


def _resolve_optional_mapping(payload, field_name):
    resolved = _load_json_or_value(payload)
    if resolved is None:
        return None

    if isinstance(resolved, dict):
        return resolved

    raise ValueError(f"Field '{field_name}' must be a mapping (JSON object or dict)")


############################################################
# Task processing functions

def run_emi_aviation_handler(topic: str, content: str):
    global client

    job_id = content.get("jobid", None)

    try:
        if job_id is None:
            raise Exception("Task data missing jobid field")

        rmtlog.print(
            job_id, f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] Received aviation department emission calculation task"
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
        emission_factor = _resolve_optional_float(content.get("emission_factor"), "emission_factor")
        phase_durations = _resolve_optional_mapping(content.get("phase_durations"), "phase_durations")
        airport_flight_schedule = _resolve_optional_mapping(content.get("airport_flight_schedule"), "airport_flight_schedule")

        # Execute aviation department calculation
        run_aviation_ghg_calc(
            input_file,
            output_file,
            emission_factor=emission_factor,
            phase_durations=phase_durations,
            airport_flight_schedule=airport_flight_schedule,
        )
        rmtlog.print(job_id, f"Aviation department emission calculation processing completed")

        remote.put(
            apipath="/computing/task",
            data={
                "id": job_id,
                "Execution Status": "Completed",
                "Execution Result": f"Aviation department emission calculation task ID {job_id} processed successfully",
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
                "Execution Result": f"Aviation department emission calculation task ID {job_id} failed to run",
            },
        )
    finally:
        client.ack(TOPIC_RUN_EMI_AVIATION)


############################################################
# Main program

def main():
    # -------------------------------------------------------------------
    # Subscribe to "TOPIC_RUN_EMI_AVIATION" topic
    if not client.subscribe(TOPIC_RUN_EMI_AVIATION, run_emi_aviation_handler):
        print(f"Failed to subscribe to topic '{TOPIC_RUN_EMI_AVIATION}'")
        client.disconnect()
        return 1
    print(f"Successfully subscribed to topic: {TOPIC_RUN_EMI_AVIATION}")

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