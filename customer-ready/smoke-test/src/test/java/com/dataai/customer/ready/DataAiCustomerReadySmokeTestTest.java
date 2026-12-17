package com.dataai.customer.ready;

import com.dataai.etl.spark.testkit.SparkTestSession;
import org.apache.spark.sql.SparkSession;
import org.junit.jupiter.api.AfterAll;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

class DataAiCustomerReadySmokeTestTest {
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
    void executesQualityFunctionsAndMatrixBalancing() {
        DataAiCustomerReadySmokeTest.Verification result =
                DataAiCustomerReadySmokeTest.verify(spark);
        assertEquals(2, result.pipeline().summary().rowsRejected());
        assertTrue(result.matrix().converged());
        assertTrue(result.functionCount() >= 35);
    }
}
