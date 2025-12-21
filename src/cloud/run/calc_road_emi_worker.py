"""
Project: CEMIS (Carbon and Environmental Modeling and Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import logging
import sys
import time
import json
import os
import traceback

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

sys.path.insert(
    0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "./", "..", "..")
)

from services.calc.emi.road_avg_speed_fraction import run_calculate_dist
from utils.remote import get_api_client, get_mq_client
from utils.logger import RemoteLogger, LoggerLevel

# Import road department calculation modules
from services.calc.emi.roads_hour_avgSpeed import run_calculate_road_avg_speed
from services.calc.emi.roads_hour_avgFlow import run_calculate_road_avg_flow
from services.calc.emi.roads_hour_EI import run_calculate_ei
from services.calc.emi.roads_hour_sourceTypeFlow import run_generate_type_flow
from services.calc.emi.roads_hour_sourceTypeEF import run_generate_type_ef

from services.calc.emi.road_avg_speed_fraction import run_calculate_dist
from services.calc.moves.moves import MOVES

TOPIC_RUN_EMI_ROAD = "emi_road_calc_job"
TOPIC_RUN_MOVES = "moves_exec_job"
TOPIC_PREPARE_MOVES = "moves_prepare_job"

client = get_mq_client()
rmtlog = RemoteLogger()

############################################################
# Task processing functions


def prepare_moves_handler(topic: str, content: str):
    global client

    job_id = content.get("jobid", None)
    
    try:
        if job_id is None:
            raise Exception("Task data missing jobid field")

        logger.info(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] Received MOVES parameter preparation task, job ID: {job_id}")
        logger.debug(f"Task details: {json.dumps(content, indent=2, ensure_ascii=False)}")
        
        rmtlog.print(
            job_id, f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] Received MOVES parameter preparation task"
        )
        rmtlog.print(
            job_id, f"Task details: {json.dumps(content, indent=2, ensure_ascii=False)}"
        )

        speed_adjustment = content.get("speed_adjustment", None)
        road_config = content.get("road_config", None)
        
        logger.info(f"Processing job ID: {job_id}, speed_adjustment: {speed_adjustment}, road_config: {road_config}")

        result_filepath = run_calculate_dist(
            speed_adjustment=speed_adjustment, road_config=road_config
        )
        
        logger.info(f"Job ID {job_id} processing completed, result file: {result_filepath}")
        rmtlog.print(job_id, f"Task ID {job_id} processing completed, result file: {result_filepath}")

        remote = get_api_client()
        remote.put(
            apipath="/computing/task",
            data={
                "id": job_id,
                "Execution Status": "Completed",
                "Execution Result": f"Task result file written to {result_filepath}",
            },
        )

        logger.info(f"Job ID {job_id} completed and reported to server")
        rmtlog.print(job_id, f"Task ID {job_id} processing completed")

    except Exception as e:
        logger.error(f"Error processing job ID {job_id}: {str(e)}")
        logger.error(traceback.format_exc())
        
        traceback.print_exc()
        rmtlog.print(job_id, f"Error processing task: {e}")
        remote = get_api_client()
        remote.put(
            apipath="/computing/task",
            data={
                "id": job_id,
                "Execution Status": "Failed",
                "Execution Result": f"Road emission calculation task ID {job_id} failed to run",
            },
        )
    finally:
        client.ack(TOPIC_PREPARE_MOVES)
        logger.debug(f"Acknowledged message for topic: {TOPIC_PREPARE_MOVES}")


def run_moves_handler(topic: str, content: str):
    global client

    job_id = content.get("jobid", None)

    try:
        if job_id is None:
            raise Exception("Task data missing jobid field")

        logger.info(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] Received MOVES execution task, job ID: {job_id}")
        logger.debug(f"Task details: {json.dumps(content, indent=2, ensure_ascii=False)}")
        
        rmtlog.print(job_id, f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] Received MOVES execution task")
        rmtlog.print(job_id, f"Task details: {json.dumps(content, indent=2, ensure_ascii=False)}")
        rmtlog.print(job_id, f"Starting MOVEs process")

        # Get MOVES parameters from content
        scenario_id = content.get("scenario_id", "default_scenario")
        parameters = content.get("parameters", {})
        
        # Initialize MOVES client
        moves = MOVES()
        
        # Run MOVES
        logger.info(f"Starting MOVES calculation for job ID: {job_id}")
        rmtlog.print(job_id, f"Starting MOVES calculation with scenario ID: {scenario_id}")
        
        result = moves.run_moves(scenario_id=scenario_id, parameters=parameters)
        
        logger.info(f"MOVES calculation completed for job ID: {job_id}")
        rmtlog.print(job_id, f"MOVES calculation completed")
        rmtlog.print(job_id, f"Result: {result.get('message', 'N/A')}")

        remote = get_api_client()
        remote.put(
            apipath="/computing/task",
            data={
                "id": job_id,
                "Execution Status": "Completed",
                "Execution Result": f"MOVES task ID {job_id} processed successfully. {result.get('message', '')}",
            },
        )

        logger.info(f"Job ID {job_id} completed and reported to server")
        rmtlog.print(job_id, f"Task ID {job_id} processing completed")

    except Exception as e:
        logger.error(f"Error processing job ID {job_id}: {str(e)}")
        logger.error(traceback.format_exc())
        
        traceback.print_exc()
        rmtlog.print(job_id, f"Error processing task: {e}")
        remote = get_api_client()
        remote.put(
            apipath="/computing/task",
            data={
                "id": job_id,
                "Execution Status": "Failed",
                "Execution Result": f"Road emission calculation task ID {job_id} failed to run",
            },
        )
    finally:
        client.ack(TOPIC_RUN_MOVES)
        logger.debug(f"Acknowledged message for topic: {TOPIC_RUN_MOVES}")


def run_emi_road_handler(topic: str, content: str):
    global client

    job_id = content.get("jobid", None)

    try:
        if job_id is None:
            raise Exception("Task data missing jobid field")

        logger.info(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] Received road emission calculation task, job ID: {job_id}")
        logger.debug(f"Task details: {json.dumps(content, indent=2, ensure_ascii=False)}")
        
        rmtlog.print(
            job_id, f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] Received road emission calculation task"
        )
        rmtlog.print(
            job_id, f"Task details: {json.dumps(content, indent=2, ensure_ascii=False)}"
        )

        logger.info(f"Start processing task ID: {job_id}")
        rmtlog.print(job_id, f"Start processing task ID: {job_id}")

        remote = get_api_client()
        remote.put(apipath="/computing/task", data={"id": job_id, "Execution Status": "In Progress"})
        
        logger.debug("Marked task as 'In Progress' in remote system")

        # Road average speed
        logger.info(f"Running calculate_road_avg_speed for job ID: {job_id}")
        run_calculate_road_avg_speed()
        logger.info(f"calculate_road_avg_speed processing completed for job ID: {job_id}")
        rmtlog.print(job_id, f"calculate_road_avg_speed processing completed")

        # Generate hourly/road-level vehicle emission factors
        logger.info(f"Running generate_type_ef for job ID: {job_id}")
        run_generate_type_ef()
        logger.info(f"generate_type_ef processing completed for job ID: {job_id}")
        rmtlog.print(job_id, f"generate_type_ef processing completed")

        # Generate hourly/road-level road average traffic flow
        logger.info(f"Running calculate_road_avg_flow for job ID: {job_id}")
        run_calculate_road_avg_flow()
        logger.info(f"calculate_road_avg_flow processing completed for job ID: {job_id}")
        rmtlog.print(job_id, f"calculate_road_avg_flow processing completed")

        # Generate hourly/road-level, vehicle-type traffic flow veh/h
        logger.info(f"Running generate_type_flow for job ID: {job_id}")
        run_generate_type_flow()
        logger.info(f"generate_type_flow processing completed for job ID: {job_id}")
        rmtlog.print(job_id, f"generate_type_flow processing completed")

        # Calculate emission intensity
        logger.info(f"Running calculate_ei for job ID: {job_id}")
        run_calculate_ei()
        logger.info(f"calculate_ei processing completed for job ID: {job_id}")
        rmtlog.print(job_id, f"calculate_ei processing completed")

        remote.put(
            apipath="/computing/task",
            data={
                "id": job_id,
                "Execution Status": "Completed",
                "Execution Result": f"Road emission calculation task ID {job_id} processed successfully",
            },
        )

        logger.info(f"Job ID {job_id} completed and reported to server")
        rmtlog.print(job_id, f"Task ID {job_id} processing completed")

    except Exception as e:
        logger.error(f"Error processing job ID {job_id}: {str(e)}")
        logger.error(traceback.format_exc())
        
        traceback.print_exc()
        rmtlog.print(job_id, f"Error processing task: {e}")
        remote = get_api_client()
        remote.put(
            apipath="/computing/task",
            data={
                "id": job_id,
                "Execution Status": "Failed",
                "Execution Result": f"Road emission calculation task ID {job_id} failed to run",
            },
        )
    finally:
        client.ack(TOPIC_RUN_EMI_ROAD)
        logger.debug(f"Acknowledged message for topic: {TOPIC_RUN_EMI_ROAD}")


############################################################
# Main program


def main():
    # Configure logging for main function
    logger = logging.getLogger(__name__ + '.main')
    
    # -------------------------------------------------------------------
    # Subscribe to "TOPIC_PREPARE_MOVES" topic
    logger.info(f"Subscribing to topic: {TOPIC_PREPARE_MOVES}")
    if not client.subscribe(TOPIC_PREPARE_MOVES, prepare_moves_handler):
        logger.error(f"Failed to subscribe to topic '{TOPIC_PREPARE_MOVES}'")
        print(f"Failed to subscribe to topic '{TOPIC_PREPARE_MOVES}'")
        client.disconnect()
        return 1
    logger.info(f"Successfully subscribed to topic: {TOPIC_PREPARE_MOVES}")
    print(f"Successfully subscribed to topic: {TOPIC_PREPARE_MOVES}")

    # -------------------------------------------------------------------
    # Subscribe to "TOPIC_RUN_MOVES" topic
    logger.info(f"Subscribing to topic: {TOPIC_RUN_MOVES}")
    if not client.subscribe(TOPIC_RUN_MOVES, run_moves_handler):
        logger.error(f"Failed to subscribe to topic '{TOPIC_RUN_MOVES}'")
        print(f"Failed to subscribe to topic '{TOPIC_RUN_MOVES}'")
        client.disconnect()
        return 1
    logger.info(f"Successfully subscribed to topic: {TOPIC_RUN_MOVES}")
    print(f"Successfully subscribed to topic: {TOPIC_RUN_MOVES}")

    # -------------------------------------------------------------------
    # Subscribe to "TOPIC_RUN_EMI_ROAD" topic
    logger.info(f"Subscribing to topic: {TOPIC_RUN_EMI_ROAD}")
    if not client.subscribe(TOPIC_RUN_EMI_ROAD, run_emi_road_handler):
        logger.error(f"Failed to subscribe to topic '{TOPIC_RUN_EMI_ROAD}'")
        print(f"Failed to subscribe to topic '{TOPIC_RUN_EMI_ROAD}'")
        client.disconnect()
        return 1
    logger.info(f"Successfully subscribed to topic: {TOPIC_RUN_EMI_ROAD}")
    print(f"Successfully subscribed to topic: {TOPIC_RUN_EMI_ROAD}")

    try:
        logger.info("Waiting for task allocation... (Press Ctrl+C to exit)")
        print("Waiting for task allocation... (Press Ctrl+C to exit)")
        # Keep running to receive messages
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        logger.info("Received keyboard interrupt, disconnecting...")
        print("\nDisconnecting...")
        client.disconnect()
        logger.info("Disconnected")
        print("Disconnected")
    except Exception as e:
        logger.error(f"Unexpected error occurred: {e}")
        logger.error(traceback.format_exc())
        traceback.print_exc()
        print(f"Unexpected error occurred: {e}")
        client.disconnect()
        return 1

    return 0


if __name__ == "__main__":
    exit_code = main()
    sys.exit(exit_code)