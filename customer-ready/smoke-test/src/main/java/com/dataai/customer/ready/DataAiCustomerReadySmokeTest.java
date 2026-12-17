package com.dataai.customer.ready;

import com.dataai.etl.spark.api.DataAiResult;
import com.dataai.etl.spark.api.RuleSpec;
import com.dataai.etl.spark.core.DataAiPipeline;
import com.dataai.etl.spark.functions.DataAiFunctionCatalog;
import com.dataai.etl.spark.functions.MatrixBalanceResult;
import com.dataai.etl.spark.functions.MatrixFunctions;
import org.apache.spark.sql.Dataset;
import org.apache.spark.sql.Row;
import org.apache.spark.sql.RowFactory;
import org.apache.spark.sql.SparkSession;
import org.apache.spark.sql.types.DataTypes;
import org.apache.spark.sql.types.StructType;

import java.util.List;

/** Executes real local Spark transformations without reading or writing customer data. */
public final class DataAiCustomerReadySmokeTest {
    static final long EXPECTED_ROWS = 4;
    static final long EXPECTED_ACCEPTED = 2;
    static final long EXPECTED_REJECTED = 2;
    static final long EXPECTED_FINDINGS = 2;
    static final long EXPECTED_MATRIX_ROWS = 4;

    private DataAiCustomerReadySmokeTest() {
    }

    public static void main(String[] args) {
        SparkSession spark = SparkSession.builder()
                .master("local[2]")
                .appName("DataAI Customer-Ready Evaluation Smoke Test")
                .config("spark.ui.enabled", "false")
                .config("spark.sql.shuffle.partitions", "2")
                .getOrCreate();
        spark.sparkContext().setLogLevel("WARN");
        try {
            Verification verification = verify(spark);
            System.out.println("DATAAI_CUSTOMER_READY_SMOKE_TEST_PASS"
                    + " rows=" + verification.pipeline().summary().rowsRead()
                    + " accepted=" + verification.pipeline().summary().rowsAccepted()
                    + " rejected=" + verification.pipeline().summary().rowsRejected()
                    + " functions=" + verification.functionCount()
                    + " matrixConverged=" + verification.matrix().converged());
        } finally {
            spark.stop();
        }
    }

    static Verification verify(SparkSession spark) {
        DataAiResult pipeline = createPipelineResult(spark);
        require("rows read", EXPECTED_ROWS, pipeline.summary().rowsRead());
        require("accepted rows", EXPECTED_ACCEPTED, pipeline.summary().rowsAccepted());
        require("rejected rows", EXPECTED_REJECTED, pipeline.summary().rowsRejected());
        require("findings", EXPECTED_FINDINGS, pipeline.findings().count());
        if (pipeline.fieldProfiles().count() < 4) {
            throw new IllegalStateException("Expected at least four field profiles.");
        }

        MatrixBalanceResult matrix = createMatrixResult(spark);
        require("balanced cells", EXPECTED_MATRIX_ROWS, matrix.balancedCells().count());
        if (!matrix.converged() || matrix.maximumError() > 0.001) {
            throw new IllegalStateException(
                    "Matrix balancing failed to converge: " + matrix.maximumError());
        }

        int functionCount = DataAiFunctionCatalog.entries().size();
        if (functionCount < 35) {
            throw new IllegalStateException(
                    "Function catalog is incomplete: expected at least 35 but found " + functionCount);
        }
        return new Verification(pipeline, matrix, functionCount);
    }

    static DataAiResult createPipelineResult(SparkSession spark) {
        StructType schema = new StructType()
                .add("Order ID", DataTypes.StringType, false)
                .add("Customer ID", DataTypes.StringType, true)
                .add("Amount", DataTypes.DoubleType, true)
                .add("Status", DataTypes.StringType, true);
        Dataset<Row> source = spark.createDataFrame(List.of(
                RowFactory.create("ORD-1001", "CUST-100", 125.50, "Open"),
                RowFactory.create("ORD-1002", null, 50.00, "Open"),
                RowFactory.create("ORD-1003", "CUST-300", -10.00, "Pending"),
                RowFactory.create("ORD-1004", "CUST-400", 75.00, "Closed")), schema);
        return DataAiPipeline.fromDataset(source)
                .normalize()
                .recordKey("order_id")
                .profile()
                .validate(
                        RuleSpec.required("customer-required", "customer_id"),
                        RuleSpec.minimum("amount-nonnegative", "amount", 0))
                .execute();
    }

    static MatrixBalanceResult createMatrixResult(SparkSession spark) {
        StructType cellsSchema = new StructType()
                .add("region", DataTypes.StringType, false)
                .add("category", DataTypes.StringType, false)
                .add("value", DataTypes.DoubleType, false);
        Dataset<Row> cells = spark.createDataFrame(List.of(
                RowFactory.create("North", "A", 10.0),
                RowFactory.create("North", "B", 20.0),
                RowFactory.create("South", "A", 30.0),
                RowFactory.create("South", "B", 40.0)), cellsSchema);
        Dataset<Row> rowTargets = spark.createDataFrame(List.of(
                RowFactory.create("North", 40.0),
                RowFactory.create("South", 60.0)), new StructType()
                .add("region", DataTypes.StringType, false)
                .add("target", DataTypes.DoubleType, false));
        Dataset<Row> columnTargets = spark.createDataFrame(List.of(
                RowFactory.create("A", 50.0),
                RowFactory.create("B", 50.0)), new StructType()
                .add("category", DataTypes.StringType, false)
                .add("target", DataTypes.DoubleType, false));
        return MatrixFunctions.balance(
                cells,
                "region",
                "category",
                "value",
                rowTargets,
                columnTargets,
                "target",
                20,
                0.001);
    }

    private static void require(String name, long expected, long actual) {
        if (expected != actual) {
            throw new IllegalStateException(
                    "Unexpected " + name + ": expected " + expected + " but found " + actual);
        }
    }

    record Verification(DataAiResult pipeline, MatrixBalanceResult matrix, int functionCount) {
    }
}
