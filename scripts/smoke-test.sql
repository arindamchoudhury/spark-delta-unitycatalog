-- Metadata operations against Unity Catalog.
SHOW CATALOGS;
SHOW NAMESPACES IN unity;
SHOW TABLES IN unity.default;

-- Table operations. These failed with NoSuchMethodError until the UC Spark
-- connector shipped a Spark 4.2 cross-build (unitycatalog-spark_4.2_2.13, new
-- in UC 0.6.0) and Delta shipped a matching delta-spark_4.2_2.13.
CREATE TABLE IF NOT EXISTS unity.default.smoke_delta (
	id INT,
	note STRING
)
USING DELTA
LOCATION 's3://warehouse/smoke_delta';

INSERT INTO unity.default.smoke_delta VALUES (1, 'smoke');

SELECT * FROM unity.default.smoke_delta;

-- Unregisters the table. The Delta files under the LOCATION stay (it is an
-- external table), so a re-run adopts them rather than starting clean.
DROP TABLE unity.default.smoke_delta;
