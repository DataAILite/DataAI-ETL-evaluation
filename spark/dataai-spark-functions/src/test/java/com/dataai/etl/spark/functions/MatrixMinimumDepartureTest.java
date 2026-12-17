package com.dataai.etl.spark.functions;

import com.dataai.etl.spark.testkit.SparkTestSession;
import org.apache.spark.sql.Dataset;
import org.apache.spark.sql.Row;
import org.apache.spark.sql.RowFactory;
import org.apache.spark.sql.SparkSession;
import org.apache.spark.sql.types.DataTypes;
import org.apache.spark.sql.types.StructType;
import org.junit.jupiter.api.AfterAll;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

import java.util.List;

import static org.apache.spark.sql.functions.col;
import static org.apache.spark.sql.functions.sum;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

class MatrixMinimumDepartureTest {
    private static SparkSession spark;

    @BeforeAll
    static void startSpark() {
        spark = SparkTestSession.create();
    }

    @AfterAll
    static void stopSpark() {
        if (spark != null) {
            spark.stop();
        }
    }

    @Test
    void matchesPositiveDifferenceFormulaFromDataAi() {
        Dataset<Row> adjusted = MatrixFunctions.minimumDepartureAdjustment(
                matrix(List.of(
                        RowFactory.create(0, 0, 5.0, 7.0),
                        RowFactory.create(0, 1, 10.0, 8.0),
                        RowFactory.create(1, 0, 4.0, 8.0),
                        RowFactory.create(1, 1, 6.0, 9.0))),
                "row_index",
                "column_index",
                "starting_value",
                "balanced_value",
                1,
                1);

        double multiplier = (6.0 + Math.sqrt(292.0)) / 16.0;
        assertEquals(8.0 * multiplier, value(adjusted, 0, 1), 1.0e-9);
        assertEquals(8.0 / multiplier, value(adjusted, 1, 0), 1.0e-9);
        assertEquals(7.0, value(adjusted, 0, 0), 1.0e-9);
        assertEquals(9.0, value(adjusted, 1, 1), 1.0e-9);
        assertEquals(6.0, value(adjusted, 0, 1) - value(adjusted, 1, 0), 1.0e-9);
        assertEquals(64.0, value(adjusted, 0, 1) * value(adjusted, 1, 0), 1.0e-9);
    }

    @Test
    void handlesZeroAndNegativeStartingDifferences() {
        Dataset<Row> equalDifference = MatrixFunctions.minimumDepartureAdjustment(
                matrix(List.of(
                        RowFactory.create(0, 0, 1.0, 1.0),
                        RowFactory.create(0, 1, 5.0, 4.0),
                        RowFactory.create(1, 0, 5.0, 9.0),
                        RowFactory.create(1, 1, 1.0, 1.0))),
                "row_index", "column_index", "starting_value", "balanced_value", 1, 1);
        assertEquals(6.0, value(equalDifference, 0, 1), 1.0e-9);
        assertEquals(6.0, value(equalDifference, 1, 0), 1.0e-9);

        Dataset<Row> negativeDifference = MatrixFunctions.minimumDepartureAdjustment(
                matrix(List.of(
                        RowFactory.create(0, 0, 1.0, 1.0),
                        RowFactory.create(0, 1, 2.0, 9.0),
                        RowFactory.create(1, 0, 8.0, 4.0),
                        RowFactory.create(1, 1, 1.0, 1.0))),
                "row_index", "column_index", "starting_value", "balanced_value", 1, 1);
        assertEquals(-6.0, value(negativeDifference, 0, 1) - value(negativeDifference, 1, 0), 1.0e-9);
        assertEquals(36.0, value(negativeDifference, 0, 1) * value(negativeDifference, 1, 0), 1.0e-9);
    }

    @Test
    void rejectsImpossibleZeroRegionAndInvalidSplit() {
        Dataset<Row> impossible = matrix(List.of(
                RowFactory.create(0, 0, 1.0, 1.0),
                RowFactory.create(0, 1, 2.0, 0.0),
                RowFactory.create(1, 0, 0.0, 4.0),
                RowFactory.create(1, 1, 1.0, 1.0)));

        assertThrows(IllegalArgumentException.class, () ->
                MatrixFunctions.minimumDepartureAdjustment(
                        impossible,
                        "row_index", "column_index", "starting_value", "balanced_value", 1, 1));
        assertThrows(IllegalArgumentException.class, () ->
                MatrixFunctions.minimumDepartureAdjustment(
                        impossible,
                        "row_index", "column_index", "starting_value", "balanced_value", 0, 1));

        Dataset<Row> nonFinite = matrix(List.of(
                RowFactory.create(0, 0, 1.0, Double.POSITIVE_INFINITY),
                RowFactory.create(0, 1, 2.0, 2.0),
                RowFactory.create(1, 0, 2.0, 2.0),
                RowFactory.create(1, 1, 1.0, 1.0)));
        assertThrows(IllegalArgumentException.class, () ->
                MatrixFunctions.minimumDepartureAdjustment(
                        nonFinite,
                        "row_index", "column_index", "starting_value", "balanced_value", 1, 1));
    }

    @Test
    void balancesAndAppliesMinimumDepartureWithExplicitOrdinals() {
        StructType cellsSchema = new StructType()
                .add("row_name", DataTypes.StringType, false)
                .add("column_name", DataTypes.StringType, false)
                .add("row_index", DataTypes.IntegerType, false)
                .add("column_index", DataTypes.IntegerType, false)
                .add("value", DataTypes.DoubleType, false);
        Dataset<Row> cells = spark.createDataFrame(List.of(
                RowFactory.create("R1", "C1", 0, 0, 10.0),
                RowFactory.create("R1", "C2", 0, 1, 20.0),
                RowFactory.create("R2", "C1", 1, 0, 30.0),
                RowFactory.create("R2", "C2", 1, 1, 40.0)), cellsSchema);
        StructType rowTargetSchema = new StructType()
                .add("row_name", DataTypes.StringType, false)
                .add("target_total", DataTypes.DoubleType, false);
        StructType columnTargetSchema = new StructType()
                .add("column_name", DataTypes.StringType, false)
                .add("target_total", DataTypes.DoubleType, false);
        Dataset<Row> rowTargets = spark.createDataFrame(List.of(
                RowFactory.create("R1", 60.0),
                RowFactory.create("R2", 40.0)), rowTargetSchema);
        Dataset<Row> columnTargets = spark.createDataFrame(List.of(
                RowFactory.create("C1", 50.0),
                RowFactory.create("C2", 50.0)), columnTargetSchema);

        MatrixBalanceResult result = MatrixFunctions.balanceWithMinimumDeparture(
                cells,
                "row_name",
                "column_name",
                "value",
                "row_index",
                "column_index",
                rowTargets,
                columnTargets,
                "target_total",
                30,
                0.001,
                1,
                1);

        double topRight = result.balancedCells()
                .filter(col("row_name").equalTo("R1").and(col("column_name").equalTo("C2")))
                .select("balanced_value")
                .first()
                .getDouble(0);
        double bottomLeft = result.balancedCells()
                .filter(col("row_name").equalTo("R2").and(col("column_name").equalTo("C1")))
                .select("balanced_value")
                .first()
                .getDouble(0);
        assertEquals(-10.0, topRight - bottomLeft, 1.0e-7);
        assertEquals(4, result.balancedCells().count());
        assertTrue(result.maximumError() >= 0.0);
    }

    @Test
    void publishesMinimumDepartureInFunctionCatalog() {
        assertTrue(DataAiFunctionCatalog.entries().stream()
                .anyMatch(entry -> entry.api().equals("MatrixFunctions.minimumDepartureAdjustment")));
    }

    private static Dataset<Row> matrix(List<Row> rows) {
        StructType schema = new StructType()
                .add("row_index", DataTypes.IntegerType, false)
                .add("column_index", DataTypes.IntegerType, false)
                .add("starting_value", DataTypes.DoubleType, false)
                .add("balanced_value", DataTypes.DoubleType, false);
        return spark.createDataFrame(rows, schema);
    }

    private static double value(Dataset<Row> matrix, int row, int column) {
        return matrix
                .filter(col("row_index").equalTo(row).and(col("column_index").equalTo(column)))
                .agg(sum("balanced_value"))
                .first()
                .getDouble(0);
    }
}
