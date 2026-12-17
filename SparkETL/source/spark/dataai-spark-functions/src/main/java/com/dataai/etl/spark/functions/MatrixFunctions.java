package com.dataai.etl.spark.functions;

import org.apache.spark.sql.Column;
import org.apache.spark.sql.Dataset;
import org.apache.spark.sql.Row;
import org.apache.spark.sql.types.DataType;
import org.apache.spark.sql.types.DataTypes;

import static org.apache.spark.sql.functions.abs;
import static org.apache.spark.sql.functions.col;
import static org.apache.spark.sql.functions.countDistinct;
import static org.apache.spark.sql.functions.lit;
import static org.apache.spark.sql.functions.max;
import static org.apache.spark.sql.functions.min;
import static org.apache.spark.sql.functions.sum;
import static org.apache.spark.sql.functions.when;

public final class MatrixFunctions {
    private static final double ZERO_TOLERANCE = 1.0e-12;
    private static final String ROW_ORDINAL = "_minimum_departure_row_ordinal";
    private static final String COLUMN_ORDINAL = "_minimum_departure_column_ordinal";

    private MatrixFunctions() {
    }

    public static Dataset<Row> crossTab(
            Dataset<Row> input,
            String rowField,
            String columnField,
            String valueField,
            Aggregation aggregation) {
        return AnalyticsFunctions.pivot(input, rowField, columnField, valueField, aggregation);
    }

    public static MatrixBalanceResult balance(
            Dataset<Row> input,
            String rowField,
            String columnField,
            String valueField,
            Dataset<Row> rowTargets,
            Dataset<Row> columnTargets,
            String targetColumn,
            int maximumIterations,
            double tolerance) {
        BalanceState state = balanceState(
                input,
                rowField,
                columnField,
                valueField,
                rowTargets,
                columnTargets,
                targetColumn,
                maximumIterations,
                tolerance);
        return completeResult(state, rowField, columnField, tolerance);
    }

    /**
     * Balances a matrix and then reproduces DataAI's minimum-departure
     * adjustment for the top-right and bottom-left matrix regions.
     *
     * <p>Row and column ordinals must be non-negative integral fields. Spark
     * DataFrames have no intrinsic row order, so callers must provide these
     * fields explicitly. The split values are zero-based boundaries: the
     * top-right region has rowOrdinal &lt; rowSplit and columnOrdinal &gt;=
     * columnSplit; the bottom-left region uses the opposite comparisons.</p>
     */
    public static MatrixBalanceResult balanceWithMinimumDeparture(
            Dataset<Row> input,
            String rowField,
            String columnField,
            String valueField,
            String rowOrdinalField,
            String columnOrdinalField,
            Dataset<Row> rowTargets,
            Dataset<Row> columnTargets,
            String targetColumn,
            int maximumIterations,
            double tolerance,
            int rowSplit,
            int columnSplit) {
        SparkFunctionSupport.requireFields(input, rowOrdinalField, columnOrdinalField);
        requireIntegralField(input, rowOrdinalField);
        requireIntegralField(input, columnOrdinalField);

        Dataset<Row> rowOrdinals = input
                .select(
                        col(rowField).alias("_row"),
                        col(rowOrdinalField).cast("long").alias(ROW_ORDINAL))
                .distinct();
        Dataset<Row> columnOrdinals = input
                .select(
                        col(columnField).alias("_column"),
                        col(columnOrdinalField).cast("long").alias(COLUMN_ORDINAL))
                .distinct();
        validateOrdinalMapping(rowOrdinals, "_row", ROW_ORDINAL, "row");
        validateOrdinalMapping(columnOrdinals, "_column", COLUMN_ORDINAL, "column");

        BalanceState state = balanceState(
                input,
                rowField,
                columnField,
                valueField,
                rowTargets,
                columnTargets,
                targetColumn,
                maximumIterations,
                tolerance);
        Dataset<Row> cellsWithOrdinals = state.cells()
                .join(rowOrdinals, "_row", "inner")
                .join(columnOrdinals, "_column", "inner");
        Dataset<Row> adjusted = minimumDepartureAdjustment(
                cellsWithOrdinals,
                ROW_ORDINAL,
                COLUMN_ORDINAL,
                "original_value",
                "balanced_value",
                rowSplit,
                columnSplit)
                .drop(ROW_ORDINAL)
                .drop(COLUMN_ORDINAL);
        double maximumError = maximumError(adjusted, state.rowControls(), state.columnControls());
        BalanceState adjustedState = new BalanceState(
                adjusted,
                state.rowControls(),
                state.columnControls(),
                state.iterations(),
                maximumError);
        return completeResult(adjustedState, rowField, columnField, tolerance);
    }

    /**
     * Adjusts the two off-diagonal regions of an already balanced matrix while
     * retaining the starting matrix's difference between their totals.
     *
     * <p>The returned DataFrame has the same columns as the input, with only
     * {@code balancedValueField} replaced. This method performs a bounded
     * aggregate action to calculate the four region totals.</p>
     */
    public static Dataset<Row> minimumDepartureAdjustment(
            Dataset<Row> input,
            String rowOrdinalField,
            String columnOrdinalField,
            String startingValueField,
            String balancedValueField,
            int rowSplit,
            int columnSplit) {
        SparkFunctionSupport.requireFields(
                input,
                rowOrdinalField,
                columnOrdinalField,
                startingValueField,
                balancedValueField);
        requireIntegralField(input, rowOrdinalField);
        requireIntegralField(input, columnOrdinalField);
        if (startingValueField.equals(balancedValueField)) {
            throw new IllegalArgumentException("Starting and balanced value fields must be different.");
        }
        if (rowSplit < 1 || columnSplit < 1) {
            throw new IllegalArgumentException("Row and column split values must be at least one.");
        }

        Column rowOrdinal = col(rowOrdinalField).cast("long");
        Column columnOrdinal = col(columnOrdinalField).cast("long");
        Column startingValue = col(startingValueField).cast("double");
        Column balancedValue = col(balancedValueField).cast("double");
        Column topRight = rowOrdinal.lt(rowSplit).and(columnOrdinal.geq(columnSplit));
        Column bottomLeft = rowOrdinal.geq(rowSplit).and(columnOrdinal.lt(columnSplit));

        Row totals = input.agg(
                min(rowOrdinal).alias("minimum_row_ordinal"),
                max(rowOrdinal).alias("maximum_row_ordinal"),
                min(columnOrdinal).alias("minimum_column_ordinal"),
                max(columnOrdinal).alias("maximum_column_ordinal"),
                min(startingValue).alias("minimum_starting_value"),
                min(balancedValue).alias("minimum_balanced_value"),
                max(abs(startingValue)).alias("maximum_absolute_starting_value"),
                max(abs(balancedValue)).alias("maximum_absolute_balanced_value"),
                sum(when(topRight, startingValue).otherwise(lit(0.0))).alias("starting_top_right"),
                sum(when(bottomLeft, startingValue).otherwise(lit(0.0))).alias("starting_bottom_left"),
                sum(when(topRight, balancedValue).otherwise(lit(0.0))).alias("balanced_top_right"),
                sum(when(bottomLeft, balancedValue).otherwise(lit(0.0))).alias("balanced_bottom_left"),
                sum(when(
                        col(rowOrdinalField).isNull()
                                .or(col(columnOrdinalField).isNull())
                                .or(col(startingValueField).isNull())
                                .or(col(balancedValueField).isNull())
                                .or(startingValue.isNull())
                                .or(balancedValue.isNull()),
                        1L).otherwise(0L)).alias("invalid_value_count"))
                .first();

        if (totals.getAs("minimum_row_ordinal") == null) {
            return input;
        }
        long invalidValueCount = number(totals, "invalid_value_count").longValue();
        if (invalidValueCount > 0) {
            throw new IllegalArgumentException(
                    "Matrix ordinal and value fields must contain only non-null numeric values.");
        }

        long minimumRowOrdinal = number(totals, "minimum_row_ordinal").longValue();
        long maximumRowOrdinal = number(totals, "maximum_row_ordinal").longValue();
        long minimumColumnOrdinal = number(totals, "minimum_column_ordinal").longValue();
        long maximumColumnOrdinal = number(totals, "maximum_column_ordinal").longValue();
        if (minimumRowOrdinal < 0 || minimumColumnOrdinal < 0) {
            throw new IllegalArgumentException("Matrix ordinals cannot be negative.");
        }
        if (minimumRowOrdinal >= rowSplit || maximumRowOrdinal < rowSplit) {
            throw new IllegalArgumentException("Row split must have matrix rows on both sides.");
        }
        if (minimumColumnOrdinal >= columnSplit || maximumColumnOrdinal < columnSplit) {
            throw new IllegalArgumentException("Column split must have matrix columns on both sides.");
        }

        double minimumStartingValue = number(totals, "minimum_starting_value").doubleValue();
        double minimumBalancedValue = number(totals, "minimum_balanced_value").doubleValue();
        finite(totals, "maximum_absolute_starting_value");
        finite(totals, "maximum_absolute_balanced_value");
        if (minimumStartingValue < 0 || minimumBalancedValue < 0) {
            throw new IllegalArgumentException("Minimum-departure adjustment requires non-negative values.");
        }

        double startingTopRight = finite(totals, "starting_top_right");
        double startingBottomLeft = finite(totals, "starting_bottom_left");
        double balancedTopRight = finite(totals, "balanced_top_right");
        double balancedBottomLeft = finite(totals, "balanced_bottom_left");
        double multiplier = minimumDepartureMultiplier(
                startingTopRight,
                startingBottomLeft,
                balancedTopRight,
                balancedBottomLeft);

        return input.withColumn(
                balancedValueField,
                when(topRight, balancedValue.multiply(multiplier))
                        .when(bottomLeft, balancedValue.divide(multiplier))
                        .otherwise(balancedValue));
    }

    private static BalanceState balanceState(
            Dataset<Row> input,
            String rowField,
            String columnField,
            String valueField,
            Dataset<Row> rowTargets,
            Dataset<Row> columnTargets,
            String targetColumn,
            int maximumIterations,
            double tolerance) {
        if (maximumIterations < 1) {
            throw new IllegalArgumentException("Maximum iterations must be at least one.");
        }
        if (tolerance < 0) {
            throw new IllegalArgumentException("Tolerance cannot be negative.");
        }
        SparkFunctionSupport.requireFields(input, rowField, columnField, valueField);
        SparkFunctionSupport.requireFields(rowTargets, rowField, targetColumn);
        SparkFunctionSupport.requireFields(columnTargets, columnField, targetColumn);

        Dataset<Row> rowControls = rowTargets
                .select(
                        col(rowField).alias("_row"),
                        col(targetColumn).cast("double").alias("_row_target"));
        Dataset<Row> columnControls = columnTargets
                .select(
                        col(columnField).alias("_column"),
                        col(targetColumn).cast("double").alias("_column_target"));
        Dataset<Row> cells = input
                .groupBy(col(rowField), col(columnField))
                .agg(sum(col(valueField).cast("double")).alias("original_value"))
                .select(
                        col(rowField).alias("_row"),
                        col(columnField).alias("_column"),
                        col("original_value"),
                        col("original_value").alias("balanced_value"));

        int iterations = 0;
        double maximumError = Double.POSITIVE_INFINITY;
        while (iterations < maximumIterations && maximumError > tolerance) {
            Dataset<Row> rowSums = cells.groupBy("_row")
                    .agg(sum("balanced_value").alias("_row_sum"));
            cells = cells
                    .join(rowControls, "_row", "left")
                    .join(rowSums, "_row", "left")
                    .withColumn(
                            "balanced_value",
                            when(col("_row_target").isNotNull().and(col("_row_sum").notEqual(0)),
                                    col("balanced_value").multiply(col("_row_target")).divide(col("_row_sum")))
                                    .otherwise(col("balanced_value")))
                    .select("_row", "_column", "original_value", "balanced_value");

            Dataset<Row> columnSums = cells.groupBy("_column")
                    .agg(sum("balanced_value").alias("_column_sum"));
            cells = cells
                    .join(columnControls, "_column", "left")
                    .join(columnSums, "_column", "left")
                    .withColumn(
                            "balanced_value",
                            when(col("_column_target").isNotNull().and(col("_column_sum").notEqual(0)),
                                    col("balanced_value").multiply(col("_column_target")).divide(col("_column_sum")))
                                    .otherwise(col("balanced_value")))
                    .select("_row", "_column", "original_value", "balanced_value");
            iterations++;
            maximumError = maximumError(cells, rowControls, columnControls);
        }
        return new BalanceState(cells, rowControls, columnControls, iterations, maximumError);
    }

    private static MatrixBalanceResult completeResult(
            BalanceState state,
            String rowField,
            String columnField,
            double tolerance) {
        Dataset<Row> finalRowSums = state.cells().groupBy("_row")
                .agg(sum("balanced_value").alias("balanced_row_total"));
        Dataset<Row> finalColumnSums = state.cells().groupBy("_column")
                .agg(sum("balanced_value").alias("balanced_column_total"));
        Dataset<Row> output = state.cells()
                .join(state.rowControls(), "_row", "left")
                .join(state.columnControls(), "_column", "left")
                .join(finalRowSums, "_row", "left")
                .join(finalColumnSums, "_column", "left")
                .withColumn("balancing_coefficient", SparkFunctionSupport.safeDivide(
                        col("balanced_value"), col("original_value")))
                .withColumn("row_difference", col("balanced_row_total").minus(col("_row_target")))
                .withColumn("column_difference", col("balanced_column_total").minus(col("_column_target")))
                .withColumn("iterations", lit(state.iterations()))
                .withColumn("converged", lit(state.maximumError() <= tolerance))
                .withColumnRenamed("_row", rowField)
                .withColumnRenamed("_column", columnField)
                .withColumnRenamed("_row_target", "row_target")
                .withColumnRenamed("_column_target", "column_target");
        return new MatrixBalanceResult(
                output,
                state.iterations(),
                state.maximumError(),
                state.maximumError() <= tolerance);
    }

    private static double maximumError(
            Dataset<Row> cells,
            Dataset<Row> rowControls,
            Dataset<Row> columnControls) {
        Dataset<Row> rowErrors = cells.groupBy("_row")
                .agg(sum("balanced_value").alias("actual"))
                .join(rowControls, "_row", "inner")
                .select(abs(col("actual").minus(col("_row_target"))).alias("error"));
        Dataset<Row> columnErrors = cells.groupBy("_column")
                .agg(sum("balanced_value").alias("actual"))
                .join(columnControls, "_column", "inner")
                .select(abs(col("actual").minus(col("_column_target"))).alias("error"));
        Row row = rowErrors.unionByName(columnErrors)
                .agg(max("error").alias("maximum_error"))
                .first();
        Object value = row.get(0);
        return value == null ? 0.0 : ((Number) value).doubleValue();
    }

    private static void validateOrdinalMapping(
            Dataset<Row> mappings,
            String keyField,
            String ordinalField,
            String label) {
        long keysWithMultipleOrdinals = mappings
                .groupBy(keyField)
                .agg(countDistinct(ordinalField).alias("ordinal_count"))
                .filter(col("ordinal_count").gt(1))
                .limit(1)
                .count();
        if (keysWithMultipleOrdinals > 0) {
            throw new IllegalArgumentException(
                    "Each " + label + " key must map to exactly one ordinal.");
        }
        long ordinalsWithMultipleKeys = mappings
                .groupBy(ordinalField)
                .agg(countDistinct(keyField).alias("key_count"))
                .filter(col("key_count").gt(1))
                .limit(1)
                .count();
        if (ordinalsWithMultipleKeys > 0) {
            throw new IllegalArgumentException(
                    "Each " + label + " ordinal must map to exactly one key.");
        }
    }

    private static void requireIntegralField(Dataset<Row> input, String field) {
        DataType type = input.schema().apply(field).dataType();
        boolean integral = type.sameType(DataTypes.ByteType)
                || type.sameType(DataTypes.ShortType)
                || type.sameType(DataTypes.IntegerType)
                || type.sameType(DataTypes.LongType);
        if (!integral) {
            throw new IllegalArgumentException(
                    "Matrix ordinal field '" + field + "' must use an integral Spark data type.");
        }
    }

    private static double minimumDepartureMultiplier(
            double startingTopRight,
            double startingBottomLeft,
            double balancedTopRight,
            double balancedBottomLeft) {
        double difference = startingTopRight - startingBottomLeft;
        double multiplier;
        if (isZero(balancedTopRight)) {
            if (!isZero(startingTopRight)) {
                throw new IllegalArgumentException(
                        "Cannot restore a positive starting top-right total from a zero balanced region.");
            }
            if (balancedBottomLeft > ZERO_TOLERANCE && startingBottomLeft > ZERO_TOLERANCE) {
                multiplier = balancedBottomLeft / startingBottomLeft;
            } else if (isZero(balancedBottomLeft) && isZero(startingBottomLeft)) {
                multiplier = 1.0;
            } else {
                throw new IllegalArgumentException(
                        "Cannot calculate a finite minimum-departure multiplier for the matrix regions.");
            }
        } else if (isZero(balancedBottomLeft)) {
            if (!isZero(startingBottomLeft)) {
                throw new IllegalArgumentException(
                        "Cannot restore a positive starting bottom-left total from a zero balanced region.");
            }
            multiplier = isZero(startingTopRight)
                    ? 1.0
                    : startingTopRight / balancedTopRight;
        } else if (isZero(difference)) {
            multiplier = Math.sqrt(balancedBottomLeft / balancedTopRight);
        } else {
            double discriminant = difference * difference
                    + 4.0 * balancedTopRight * balancedBottomLeft;
            double root = Math.sqrt(discriminant);
            multiplier = difference < 0
                    ? (2.0 * balancedBottomLeft) / (root - difference)
                    : (difference + root) / (2.0 * balancedTopRight);
        }
        if (!Double.isFinite(multiplier) || multiplier <= ZERO_TOLERANCE) {
            throw new IllegalArgumentException(
                    "Minimum-departure adjustment produced a non-positive or non-finite multiplier.");
        }
        return multiplier;
    }

    private static boolean isZero(double value) {
        return Math.abs(value) <= ZERO_TOLERANCE;
    }

    private static Number number(Row row, String field) {
        Object value = row.getAs(field);
        if (!(value instanceof Number)) {
            throw new IllegalArgumentException("Matrix aggregate '" + field + "' is not numeric.");
        }
        return (Number) value;
    }

    private static double finite(Row row, String field) {
        double value = number(row, field).doubleValue();
        if (!Double.isFinite(value)) {
            throw new IllegalArgumentException("Matrix aggregate '" + field + "' must be finite.");
        }
        return value;
    }

    private record BalanceState(
            Dataset<Row> cells,
            Dataset<Row> rowControls,
            Dataset<Row> columnControls,
            int iterations,
            double maximumError) {
    }
}
