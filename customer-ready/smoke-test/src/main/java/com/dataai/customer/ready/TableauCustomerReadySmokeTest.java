package com.dataai.customer.ready;

import com.dataai.etl.spark.api.DataAiResult;
import com.dataai.etl.spark.functions.MatrixBalanceResult;
import com.dataai.etl.spark.tableau.TableauFunctionOutputs;
import com.dataai.etl.spark.tableau.TableauOutputBundle;
import com.dataai.etl.spark.tableau.TableauOutputs;
import org.apache.spark.sql.Dataset;
import org.apache.spark.sql.Row;
import org.apache.spark.sql.SparkSession;

import java.time.Instant;

/** Verifies the optional Tableau output adapter in addition to the core library. */
public final class TableauCustomerReadySmokeTest {
    private TableauCustomerReadySmokeTest() {
    }

    public static void main(String[] args) {
        SparkSession spark = SparkSession.builder()
                .master("local[2]")
                .appName("DataAI Tableau Customer-Ready Evaluation Smoke Test")
                .config("spark.ui.enabled", "false")
                .config("spark.sql.shuffle.partitions", "2")
                .getOrCreate();
        spark.sparkContext().setLogLevel("WARN");
        try {
            DataAiResult result = DataAiCustomerReadySmokeTest.createPipelineResult(spark);
            TableauOutputBundle tableau = TableauOutputs.from(result);
            if (tableau.pipelineRuns().count() != 1 || tableau.dashboardMetrics().count() != 1) {
                throw new IllegalStateException("Tableau run and dashboard outputs were not created.");
            }

            MatrixBalanceResult balance = DataAiCustomerReadySmokeTest.createMatrixResult(spark);
            Dataset<Row> matrix = TableauFunctionOutputs.matrixBalance(
                    balance,
                    result.summary().runId() + "-matrix",
                    Instant.now(),
                    result.summary().libraryVersion());
            if (matrix.count() != DataAiCustomerReadySmokeTest.EXPECTED_MATRIX_ROWS) {
                throw new IllegalStateException("Tableau matrix output has an unexpected row count.");
            }
            System.out.println("DATAAI_TABLEAU_SMOKE_TEST_PASS"
                    + " dashboardRows=1 matrixRows=" + matrix.count()
                    + " matrixConverged=" + balance.converged());
        } finally {
            spark.stop();
        }
    }
}
