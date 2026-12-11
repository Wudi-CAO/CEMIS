#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project: CEMIS (Community Emission Modeling Information System)
Author: CEMIS Dev Group
License: Apache License 2.0 with Commons Clause - Non-commercial use only
"""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd


# Default parameter values, used only when callers do not supply overrides.
DEFAULT_EI_CO2 = 3.15  # kg/kg
DEFAULT_PHASE_DURATIONS = {
    'T/O': 42,     # Takeoff
    'C/O': 132,    # Climb
    'App': 240,    # Approach
    'Idle': 1560   # Taxiing
}
DEFAULT_AIRPORT_FLIGHTS = {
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

# Function to calculate emissions for each phase
def calculate_emission(row, stage, total_flights, emission_factor, phase_durations):
    """
    Calculate carbon emissions for a specific aircraft type in a given phase
    stage: 'T/O', 'C/O', 'App' or 'Idle'
    total_flights: Number of equivalent complete LTO cycles for the month
    """
    # Calculate actual number of flights for this aircraft type
    ac_flights = row['proportion'] * total_flights
    
    # Taxiing phase uses only 1 engine, other phases use all engines
    engine_count = 1 if stage == 'Idle' else row['Engine number']
    
    # Get fuel flow rate
    fuel_col = f'Fuel Flow {stage}(kg/s)'
    fuel_flow = row.get(fuel_col, 0)
    
    # Calculate emissions
    emission_kg = emission_factor * fuel_flow * engine_count * phase_durations[stage] * ac_flights
    
    return emission_kg


def run_aviation_ghg_calc(
    input_file,
    output_file,
    emission_factor=None,
    phase_durations=None,
    airport_flight_schedule=None,
    *,
    counts_are_movements=False,
):
    """
    Execute aviation sector GHG calculation
    
    Args:
        input_file (str): Input CSV file path
        output_file (str): Output CSV file path
        emission_factor (float, optional): EI_CO2 value in kg/kg
        phase_durations (dict, optional): Mapping of phase name to duration (seconds)
        airport_flight_schedule (dict, optional): Monthly counts per airport
        counts_are_movements (bool): Interpret counts as takeoffs plus landings.
            The default preserves the existing API's complete-cycle calculation.
            The Beijing 2021 revision sets this to True.
    """
    
    # Determine effective parameters (fall back to defaults when not provided)
    emission_factor = emission_factor if emission_factor is not None else DEFAULT_EI_CO2
    phase_durations = phase_durations if phase_durations is not None else DEFAULT_PHASE_DURATIONS
    airport_flight_schedule = (
        airport_flight_schedule
        if airport_flight_schedule is not None
        else DEFAULT_AIRPORT_FLIGHTS
    )

    # Read aircraft and fuel flow data
    try:
        # Read CSV file using Pandas
        df_aircraft = pd.read_csv(input_file)
        
        # Remove summary rows
        df_aircraft = df_aircraft[df_aircraft['aircraft'] != 'sum'].copy()
        
        # Replace empty strings with NaN, then fill with 0
        fuel_columns = ['Fuel Flow T/O(kg/s)', 'Fuel Flow C/O(kg/s)', 
                        'Fuel Flow App(kg/s)', 'Fuel Flow Idle(kg/s)']
        df_aircraft[fuel_columns] = df_aircraft[fuel_columns].replace('', np.nan).fillna(0).astype(float)
        numeric_columns = ['proportion', 'Engine number', *fuel_columns]
        df_aircraft[numeric_columns] = df_aircraft[numeric_columns].apply(pd.to_numeric)
        values = df_aircraft[numeric_columns].to_numpy(dtype=float)
        if df_aircraft.empty or not np.isfinite(values).all() or (values < 0).any():
            raise ValueError("Fleet CSV must contain aircraft with finite, nonnegative weights, engine counts and fuel flows")
        
    except Exception as e:
        print(f"Error reading data file: {str(e)}")
        return False

    # List to store all results
    all_results = []

    # Iterate through both airports
    for airport_name, monthly_data in airport_flight_schedule.items():
        print(f"\nStarting carbon emission calculation for {airport_name}...")
        
        # Create empty results list for this airport
        airport_results = []
        
        # Iterate through all months for this airport
        for month, total_flights in monthly_data.items():
            # The Beijing case counts takeoff and landing as two movements.
            # Keep fractional equivalent cycles for months with odd counts.
            lto_cycles = total_flights / 2 if counts_are_movements else total_flights

            # Calculate emissions for each phase
            emission_to = 0
            emission_co = 0
            emission_app = 0
            emission_idle = 0
            
            # Iterate through all aircraft types to calculate emissions
            for _, row in df_aircraft.iterrows():
                emission_to += calculate_emission(row, 'T/O', lto_cycles, emission_factor, phase_durations)
                emission_co += calculate_emission(row, 'C/O', lto_cycles, emission_factor, phase_durations)
                emission_app += calculate_emission(row, 'App', lto_cycles, emission_factor, phase_durations)
                emission_idle += calculate_emission(row, 'Idle', lto_cycles, emission_factor, phase_durations)
            
            # Total emissions
            total_emission = emission_to + emission_co + emission_app + emission_idle
            
            # Convert to tons (divide by 1000)
            emission_to_t = emission_to / 1000
            emission_co_t = emission_co / 1000
            emission_app_t = emission_app / 1000
            emission_idle_t = emission_idle / 1000
            total_emission_t = total_emission / 1000
            
            # Store results (in tons)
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
        
        # Add annual summary row for this airport
        airport_df = pd.DataFrame(airport_results)
        
        # Calculate annual summary data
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
        
        # Add summary row to airport results
        airport_results.append(all_month_row)
        
        # Add results for this airport to the overall results list
        all_results.extend(airport_results)

    # Create DataFrame for all results
    df_all_results = pd.DataFrame(all_results)

    # Print total emissions for all months
    print("\n" + "=" * 60)
    print("Monthly total emissions by airport (tons):")
    print("=" * 60)
    for _, row in df_all_results.iterrows():
        month_label = row['Month'] if row['Month'] != 'All_month' else 'Annual Summary'
        print(f"{row['Airport']} - {month_label}: {row['Total Emissions(t)']:,.3f} t")
    print("=" * 60)

    # Save all results to CSV
    df_all_results.to_csv(output_file, index=False)
    print(f"Carbon emission accounting for all airports completed, results saved to {output_file}")
    
    return True


def read_beijing_movements(path):
    """Read airport-month movement counts without rounding or rescaling them."""
    columns = ['Airport', 'Month', 'Movements']
    rows = pd.read_csv(path, usecols=columns)[columns]
    if rows.empty or rows.isna().any().any():
        raise ValueError("Movement CSV must contain complete airport-month rows")
    if rows.duplicated(['Airport', 'Month']).any():
        raise ValueError("Movement CSV contains a duplicate airport-month row")

    schedule = {}
    for airport, month, movements in rows.itertuples(index=False, name=None):
        if airport not in DEFAULT_AIRPORT_FLIGHTS or month not in DEFAULT_AIRPORT_FLIGHTS[airport]:
            raise ValueError(f"Unexpected Beijing 2021 airport or month: {airport}, {month}")
        count = float(movements)
        if not count.is_integer() or count < 0:
            raise ValueError(f"Movements must be a nonnegative integer: {airport}, {month}")
        schedule.setdefault(airport, {})[month] = int(count)
    return schedule


def main():
    parser = argparse.ArgumentParser(description="Reproduce the Beijing 2021 aviation LTO calculation.")
    parser.add_argument('--fleet', type=Path, required=True, help="Aircraft and fuel-flow CSV")
    parser.add_argument(
        '--movements', type=Path, help="Airport-month movements CSV. Defaults to the archived Beijing 2021 schedule."
    )
    parser.add_argument('--output', type=Path, required=True, help="Destination for the emissions CSV")
    args = parser.parse_args()

    inputs = [args.fleet.resolve()]
    if args.movements is not None:
        inputs.append(args.movements.resolve())
    if args.output.resolve() in inputs:
        parser.error("Output must differ from the input files")

    try:
        schedule = read_beijing_movements(args.movements) if args.movements is not None else None
        success = run_aviation_ghg_calc(
            args.fleet,
            args.output,
            airport_flight_schedule=schedule,
            counts_are_movements=True,
        )
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    return 0 if success else 1


if __name__ == '__main__':
    raise SystemExit(main())
