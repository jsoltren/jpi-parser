# JPI Binary Data Parser

A Python-based parser designed to extract engine telemetry data from binary `.JPI` files (Protocol ID 2).

## Features

- **Comprehensive Extraction**: Parses EGT (Exhaust Gas Temperature), CHT (Cylinder Head Temperature), RPM, MAP (Manifold Absolute Pressure), OLT (Oil Temperature), and FF (Fuel Flow).
- **Statistical Analysis**: Automatically calculates sum, sum of squares, and counts for each sensor to provide mean and variance.
- **Correlation Support**: Computatess pair statistics (e.g., EGT vs. CHT) to facilitate correlation and regression analysis.
- **CSV Export**: Option to export raw time-series data to CSV for easy analysis in spreadsheet software or Python/Pandas.

## Installation

No external dependencies are required for the core parser. It uses only standard Python libraries.

## Usage

### Basic Parsing (JSON Output)
To parse a file and output the statistical summary as JSON to stdout:

```bash
python3 parse_jpi_v5.py <path_to_file.JPI>
```

### Parsing with CSV Export
To parse a file and export the full time-series data to a CSV file:

```bash
python3 parse_jpi_v5.py <path_to_file.JPI> --csv <output_file.csv>
```

## Technical Details

The parser handles the delta-compressed binary format used by JPI engine monitors. It correctly processes sensor bit-mapping, scaling factors, and the complex bit-packing used for sensor values and control indices.
