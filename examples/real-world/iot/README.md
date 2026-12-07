# IoT sensor data validation example

This example demonstrates data quality validation for IoT/sensor time-series data using HeldToSpec.

## Overview

IoT sensor networks generate massive volumes of time-series data that require quality validation to detect sensor malfunctions, data gaps, and anomalies. This example showcases validation checks commonly applied to industrial sensor monitoring systems.

## Sample data

The `sensor_readings.csv` file contains 54 sensor readings from 7 sensors with intentional data quality issues:

| Issue | Sensor | Row | Description |
|-------|--------|-----|-------------|
| **Missing reading** | SENS001 | row 5 | 00:20:00 reading missing (creates 10-min gap) |
| **Temperature spike** | SENS002 | 00:25 | 150°C reading (sensor malfunction) |
| **Low battery** | SENS003 | multiple | Battery dropping from 5.2% to 3.6% |
| **Missing temperature** | SENS003 | 00:25 | Null temperature during critical battery |
| **Temperature drop** | SENS005 | 00:15 | -40°C reading (invalid/impossible) |
| **Missing battery** | SENS006 | 00:00 | Null battery_level on first reading |
| **Stuck sensor** | SENS007 | all | All readings identical (zero variance); not flagged by this config, see below |

## Validation checks

| Check | Metric | Threshold | Purpose |
|-------|--------|-----------|---------|
| Sensor ID completeness | `column_null_percentage` | max: 0% | All readings must have sensor ID |
| Temperature completeness | `column_null_percentage` | max: 2% | Flag missing temperature data |
| Battery completeness | `column_null_percentage` | max: 1% | Power monitoring critical |
| Sensor ID format | `regex_match` | min: 100% | Validate SENSXXX format |
| **Temperature range** | `column_min`/`column_max` | -30°C to 60°C | Detect sensor malfunctions |
| Humidity range | `column_min`/`column_max` | 0-100% | Physical validity |
| Battery range | `column_min`/`column_max` | 0-100% | Valid percentage |
| Status values | `regex_match` | min: 100% | Known status codes only |
| Location format | `regex_match` | min: 100% | ZONE_X format |
| Temperature variance | `column_stddev` | min: 0.1 | Flags a flat temperature column; computed across all sensors, so it does not flag SENS007 alone |

## Running the example

From the repository root:

```bash
# Run validation
heldtospec -c examples/real-world/iot/config.yaml

# Output as JSON
heldtospec -c examples/real-world/iot/config.yaml --format json --out results.json
```

## Expected results

The validation will detect **3 threshold violations**:

1. **Battery level null**: 1.85% missing (exceeds 1% max threshold)
2. **Temperature minimum**: -40°C (below -30°C physical limit)
3. **Temperature maximum**: 150°C (above 60°C physical limit)

## Use cases

This example is applicable for:

- **Industrial monitoring**: Factory floor sensor networks
- **Smart buildings**: HVAC and environmental sensors
- **Agriculture**: Field sensor validation
- **Cold chain logistics**: Temperature monitoring validation
- **Predictive maintenance**: Detecting sensor drift/failure
- **Energy management**: Power and environmental monitoring

## Data model

| Column | Type | Description |
|--------|------|-------------|
| sensor_id | string | Unique sensor identifier (SENS001-SENS007) |
| timestamp | datetime | Reading timestamp (5-minute intervals) |
| temperature | float | Temperature in Celsius |
| humidity | float | Relative humidity percentage (0-100) |
| pressure | float | Atmospheric pressure in hPa |
| battery_level | float | Battery percentage (0-100) |
| status | string | ACTIVE, INACTIVE, LOW_BATTERY, CRITICAL, etc. |
| location | string | Deployment zone (ZONE_A through ZONE_F) |

## Time-series specific checks

For production IoT systems, consider adding:

- **Gap detection**: Identify missing readings in time-series
- **Timestamp ordering**: Ensure monotonic timestamps
- **Rate of change**: Detect impossible value changes between readings
- **Outlier detection**: Z-score based anomaly flagging
- **Sensor correlation**: Cross-validate related sensors

## Extending this example

```yaml
# Example: Detect duplicate timestamps (same sensor, same time)
- name: no_duplicate_timestamps
  dataset: sensors
  scope: each_column
  column_metrics:
    - cols: ["timestamp"]
      metrics:
        - duplicate_timestamps

# Example: Check timestamp ordering
- name: timestamp_ordering
  dataset: sensors
  scope: each_column
  column_metrics:
    - cols: ["timestamp"]
      metrics:
        - timestamp_ordering
```
