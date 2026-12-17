#!/usr/bin/env python3
"""Build uniform, customer-facing DataAI ETL evaluation ZIPs."""

from __future__ import annotations

import hashlib
import io
import json
import shutil
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath


REPOSITORY = Path(__file__).resolve().parents[2]
UPLOAD_EVALUATION = Path(r"C:\uploads\SAVEDFILES\DataAIETLevaluation")
DESTINATION = Path(r"C:\uploads\SAVEDFILES\DataAIETLevalCustomerReady")
VERSION = "0.1.0-SNAPSHOT"
NUGET_VERSION = "0.1.0-evaluation.1"
ZIP_TIME = (2026, 9, 26, 0, 0, 0)
SMOKE_JAR = REPOSITORY / "customer-ready" / "smoke-test" / "target" / f"dataai-customer-ready-smoke-test-{VERSION}.jar"
SMOKE_TEMPLATE = REPOSITORY / "customer-ready" / "templates" / "smoke-test"
NUGET_SMOKE_TEMPLATE = REPOSITORY / "customer-ready" / "templates" / "nuget-smoke-test"

COMMON_JARS = {
    f"dataai-spark-api-{VERSION}.jar": REPOSITORY / "spark" / "dataai-spark-api" / "target" / f"dataai-spark-api-{VERSION}.jar",
    f"dataai-spark-quality-{VERSION}.jar": REPOSITORY / "spark" / "dataai-spark-quality" / "target" / f"dataai-spark-quality-{VERSION}.jar",
    f"dataai-spark-core-{VERSION}.jar": REPOSITORY / "spark" / "dataai-spark-core" / "target" / f"dataai-spark-core-{VERSION}.jar",
    f"dataai-spark-functions-{VERSION}.jar": REPOSITORY / "spark" / "dataai-spark-functions" / "target" / f"dataai-spark-functions-{VERSION}.jar",
    f"dataai-spark-cli-{VERSION}.jar": REPOSITORY / "spark" / "dataai-spark-cli" / "target" / f"dataai-spark-cli-{VERSION}.jar",
}


@dataclass(frozen=True)
class Product:
    key: str
    display: str
    package_folder: str
    output_name: str
    source_zip: str | None
    nested_customer_zip: str | None
    prerequisites: tuple[str, ...]
    steps: tuple[str, ...]
    adapter: str | None = None
    source_label: str = ""


PRODUCTS = (
    Product(
        "dotnet",
        ".NET pipelines",
        "DataAI_ETL_DotNet_Evaluation",
        "DataAI_ETL_DotNet_Evaluation.zip",
        None,
        None,
        (".NET 8 SDK", "Java 17", "Apache Spark 3.5.0 with Scala 2.12"),
        (
            "Review LICENSE.md before installation.",
            "Run nuget-smoke-test\\run-nuget-smoke-test.ps1 to restore both packages from the local install folder and verify their assemblies and embedded DataAI JARs.",
            "Add Yanbor.DataAI.Etl.Spark from the customer's approved private feed or the extracted install folder.",
            "Generate the quality-job JSON and spark-submit argument list in the customer's .NET application.",
            "Run the generated command only against approved non-production Spark tables and verify the selected outputs.",
        ),
        source_label="NuGet evaluation packages",
    ),
    Product(
        "ssis",
        "SSIS",
        "DataAI_ETL_SSIS_Evaluation",
        "DataAI_ETL_SSIS_Evaluation.zip",
        "SparkETL.zip",
        "SparkETL/distribution/DataAI_ETL_Spark_Evaluation.zip",
        ("Java 17", "Apache Spark 3.5.0 with Scala 2.12", "SSIS execution host able to invoke the approved Spark job"),
        (
            "Review LICENSE.md and extract the ZIP on the approved SSIS execution host.",
            "Run smoke-test\\run-smoke-test.ps1 to verify the delivered DataAI libraries with fictional in-memory rows.",
            "Use an SSIS Execute Process Task or an approved scheduler to invoke spark-submit with lib\\dataai-spark-cli-0.1.0-SNAPSHOT.jar and a customer-owned JSON configuration.",
            "Keep credentials in the customer's SSIS/Spark secret mechanism; do not put them in DataAI configuration files.",
            "Verify clean, rejected, findings, and profile tables in isolated evaluation schemas. No SSIS MSI is included.",
        ),
        source_label="Spark customer evaluation archive",
    ),
    Product(
        "iris",
        "InterSystems IRIS",
        "DataAI_ETL_IRIS_Evaluation",
        "DataAI_ETL_IRIS_Evaluation.zip",
        "DataAIETLIRIS.zip",
        "DataAIETLIRIS/distribution/DataAI_ETL_IRIS_Evaluation.zip",
        ("Java 17", "Apache Spark 3.5.0 with Scala 2.12", "Running InterSystems IRIS instance", "Customer-supplied compatible InterSystems JDBC driver"),
        (
            "Review LICENSE.md and use an isolated IRIS evaluation namespace.",
            "Run smoke-test\\run-smoke-test.ps1 for the local DataAI library check.",
            "Execute smoke-test\\iris-live\\setup-evaluation.sql in the isolated namespace.",
            "Run smoke-test\\iris-live\\run-smoke-test.ps1 with the path to the customer-supplied IRIS JDBC driver.",
            "Require DATAAI_IRIS_SMOKE_TEST_PASS and inspect the written DataAI tables with verify-results.sql.",
        ),
        adapter="iris",
        source_label="IRIS controlled evaluation archive",
    ),
    Product(
        "oracle",
        "Oracle AIDP Spark",
        "DataAI_ETL_Oracle_AIDP_Evaluation",
        "DataAI_ETL_Oracle_AIDP_Evaluation.zip",
        "DataAIETLOracle.zip",
        "Oracle/distribution/DataAI_ETL_Oracle_Evaluation.zip",
        ("Java 17", "Apache Spark 3.5.0 with Scala 2.12", "Customer-controlled Oracle AIDP or OCI Data Flow evaluation environment"),
        (
            "Review LICENSE.md and run smoke-test\\run-smoke-test.ps1 on compatible local or edge-node Spark.",
            "Upload the DataAI JARs to a customer-controlled artifact location visible to the Oracle Spark job.",
            "Create isolated source and output schemas and grant the evaluation job identity minimum permissions.",
            "Run the configuration-driven CLI or embed the libraries in the Oracle Spark application.",
            "Verify output row counts, quality findings, matrix results, permissions, and retry behavior on the exact Oracle runtime.",
        ),
        source_label="Oracle customer evaluation archive",
    ),
    Product(
        "talend-mulesoft",
        "Talend / MuleSoft",
        "DataAI_ETL_Talend_MuleSoft_Evaluation",
        "DataAI_ETL_Talend_MuleSoft_Evaluation.zip",
        "DataAIETLMaven.zip",
        "Maven/distribution/DataAI_ETL_Maven_Evaluation.zip",
        ("Java 17", "Apache Spark 3.5.0 with Scala 2.12", "Customer-approved Talend or MuleSoft process capable of invoking the Spark job or Java wrapper"),
        (
            "Review LICENSE.md and run smoke-test\\run-smoke-test.ps1.",
            "Install the supplied Maven artifacts into the customer's private repository or application build.",
            "Have Talend invoke the Spark job directly, or expose a customer-owned Java wrapper for MuleSoft orchestration.",
            "Keep customer records and credentials inside the customer's runtime; DataAI requires no hosted service.",
            "Verify the integration and error handling in an isolated evaluation pipeline. No MuleSoft connector archive is claimed.",
        ),
        source_label="Maven customer evaluation archive",
    ),
    Product(
        "alteryx",
        "Alteryx",
        "DataAI_ETL_Alteryx_Evaluation",
        "DataAI_ETL_Alteryx_Evaluation.zip",
        "DataAIETLAlteryx.zip",
        "DataAIETLAlteryx/distribution/DataAI_ETL_Alteryx_Evaluation.zip",
        ("Windows 64-bit", "Alteryx Designer 2026.1 with AMP", "Java 17", "Apache Spark 3.5.0 with Scala 2.12"),
        (
            "Review LICENSE.md, then install install\\DataAI_ETL_Alteryx_2026_1_Evaluation.yxi in Alteryx Designer.",
            "Run smoke-test\\run-smoke-test.ps1 separately to verify the delivered DataAI libraries.",
            "Add DataAI ETL Quality to an AMP workflow and configure the customer-selected spark-submit executable and evaluation tables.",
            "Accept the evaluation terms in the tool, run the workflow, and require status Succeeded with exit code 0.",
            "Inspect only the customer-selected Spark output tables. External Designer/Server validation remains customer-specific.",
        ),
        source_label="Alteryx customer evaluation archive",
    ),
    Product(
        "powerbi",
        "Power BI",
        "DataAI_ETL_PowerBI_Evaluation",
        "DataAI_ETL_PowerBI_Evaluation.zip",
        "DataAIETLMicrosoft.zip",
        "Microsoft/distribution/DataAI_ETL_Microsoft_Evaluation.zip",
        ("Java 17", "Apache Spark 3.5.0 with Scala 2.12", "Power BI Desktop or Service", "Customer-supported Spark, Databricks, Fabric, or SQL connector path"),
        (
            "Review LICENSE.md and run smoke-test\\run-smoke-test.ps1.",
            "Run DataAI in the customer-controlled Spark pipeline and persist approved output tables or views.",
            "Connect Power BI to those outputs through the customer's supported native connector or gateway.",
            "Build visuals from run, quality-finding, profile, analytical, and matrix outputs; validate refresh and row-level security.",
            "No Power BI custom connector (.mez) is included or required by this library integration.",
        ),
        source_label="Microsoft customer evaluation archive",
    ),
    Product(
        "tableau",
        "Tableau",
        "DataAI_ETL_Tableau_Evaluation",
        "DataAI_ETL_Tableau_Evaluation.zip",
        None,
        None,
        ("Tableau Desktop for the included Accelerator", "Java 17 and Apache Spark 3.5.0 with Scala 2.12 for live DataAI processing", "Customer-supported Spark SQL or Databricks connector for live data"),
        (
            "Review LICENSE.md and open install\\DataAI_ETL_Accelerator.twbx in Tableau Desktop to inspect the fictional embedded data.",
            "Run smoke-test\\run-smoke-test.ps1 to verify the DataAI libraries and Tableau adapter.",
            "Persist the desired Tableau output DataFrames from the customer-controlled Spark application.",
            "Replace the Accelerator sample source with the approved Spark SQL or Databricks tables and validate relationships and refresh.",
            "Complete visual, accessibility, connector, permissions, and supported-Tableau-version checks before purchase.",
        ),
        adapter="tableau",
        source_label="Tableau customer integration assets",
    ),
    Product(
        "aws",
        "AWS Glue / EMR",
        "DataAI_ETL_AWS_Evaluation",
        "DataAI_ETL_AWS_Evaluation.zip",
        "DataAIETLAWS.zip",
        "AWS/distribution/DataAI_ETL_AWS_Evaluation.zip",
        ("Java 17", "Apache Spark 3.5.0 with Scala 2.12", "Customer-controlled AWS account and Glue, EMR, or EMR Serverless evaluation runtime"),
        (
            "Review LICENSE.md and run smoke-test\\run-smoke-test.ps1.",
            "Upload the DataAI JARs to a private S3 location and grant the job identity read-only artifact access.",
            "Attach the JARs to the selected Glue, EMR, or EMR Serverless Spark job.",
            "Run only against isolated evaluation sources and customer-selected outputs.",
            "Verify IAM, networking, catalog, Spark/Scala compatibility, output rows, and matrix convergence on the exact AWS runtime.",
        ),
        source_label="AWS customer evaluation archive",
    ),
    Product(
        "databricks",
        "Databricks",
        "DataAI_ETL_Databricks_Evaluation",
        "DataAI_ETL_Databricks_Evaluation.zip",
        "DataAIETLDatabricks.zip",
        "Databricks/distribution/DataAI_ETL_Databricks_Evaluation.zip",
        ("Databricks workspace with customer-controlled compute", "Java 17 / Spark 3.5 / Scala 2.12-compatible target runtime", "Unity Catalog permissions for evaluation files and tables"),
        (
            "Review LICENSE.md and run smoke-test\\run-smoke-test.ps1 on a compatible Spark machine when available.",
            "Upload the DataAI JARs and platform notebooks to a customer-controlled workspace or Unity Catalog volume.",
            "Attach the JARs to isolated evaluation compute and run 00_INSTALL_AND_VERIFY.py first.",
            "Run the quality, analytics, matrix, and BI notebooks using only fictional or approved non-production data.",
            "Verify output ownership, cluster policy, access controls, and runtime compatibility before broader use.",
        ),
        source_label="Databricks customer evaluation archive",
    ),
    Product(
        "google-cloud",
        "Google Cloud Dataproc",
        "DataAI_ETL_Google_Cloud_Evaluation",
        "DataAI_ETL_Google_Cloud_Evaluation.zip",
        "DataAIETLGoogle.zip",
        "Google/distribution/DataAI_ETL_Google_Evaluation.zip",
        ("Java 17", "Apache Spark 3.5.0 with Scala 2.12", "Customer-controlled Google Cloud project and Dataproc evaluation runtime"),
        (
            "Review LICENSE.md and run smoke-test\\run-smoke-test.ps1.",
            "Upload the DataAI JARs to a private Cloud Storage location and grant the Dataproc identity minimum access.",
            "Attach the JARs to the selected Dataproc Serverless batch or cluster job.",
            "Run only against isolated evaluation sources and customer-selected outputs.",
            "Verify IAM, networking, catalog, runtime compatibility, output rows, and matrix convergence on the exact Google Cloud runtime.",
        ),
        source_label="Google Cloud customer evaluation archive",
    ),
)


def crlf(value: str) -> bytes:
    normalized = value.replace("\r\n", "\n").replace("\r", "\n").rstrip("\n") + "\n"
    return normalized.replace("\n", "\r\n").encode("utf-8")


def read_outer_inner(product: Product) -> dict[str, bytes]:
    if not product.source_zip or not product.nested_customer_zip:
        return {}
    source = REPOSITORY / product.source_zip
    with zipfile.ZipFile(source) as outer:
        data = outer.read(product.nested_customer_zip)
    with zipfile.ZipFile(io.BytesIO(data)) as inner:
        files = {entry.filename: inner.read(entry) for entry in inner.infolist() if not entry.is_dir()}
    roots = {PurePosixPath(name).parts[0] for name in files}
    if len(roots) == 1 and all(len(PurePosixPath(name).parts) > 1 for name in files):
        files = {PurePosixPath(name).relative_to(next(iter(roots))).as_posix(): data for name, data in files.items()}
    return files


def add(files: dict[str, bytes], name: str, data: bytes) -> None:
    safe = PurePosixPath(name)
    if safe.is_absolute() or ".." in safe.parts:
        raise ValueError(f"Unsafe package path: {name}")
    if name in files and files[name] != data:
        raise ValueError(f"Conflicting package path: {name}")
    files[name] = data


def add_common_jars(files: dict[str, bytes], product: Product) -> None:
    for name, path in COMMON_JARS.items():
        if not path.is_file():
            raise FileNotFoundError(f"Build the Maven reactor first: {path}")
        add(files, f"lib/{name}", path.read_bytes())
    if product.adapter:
        path = REPOSITORY / product.adapter.capitalize() / "target" / f"dataai-spark-{product.adapter}-{VERSION}.jar"
        if product.adapter == "iris":
            path = REPOSITORY / "IRIS" / "target" / f"dataai-spark-iris-{VERSION}.jar"
        if not path.is_file():
            raise FileNotFoundError(f"Adapter JAR is missing: {path}")
        add(files, f"lib/{path.name}", path.read_bytes())


def add_smoke_test(files: dict[str, bytes], product: Product) -> None:
    if not SMOKE_JAR.is_file():
        raise FileNotFoundError(f"Build the customer-ready smoke test first: {SMOKE_JAR}")
    add(files, f"smoke-test/{SMOKE_JAR.name}", SMOKE_JAR.read_bytes())
    for path in sorted(SMOKE_TEMPLATE.rglob("*")):
        if path.is_file():
            add(files, f"smoke-test/{path.relative_to(SMOKE_TEMPLATE).as_posix()}", path.read_bytes())

    if product.key == "iris":
        iris_files = read_outer_inner(product)
        for name, data in iris_files.items():
            if not name.startswith("smoke-test/"):
                continue
            relative = name.removeprefix("smoke-test/")
            if relative == f"dataai-iris-evaluation-smoke-test-{VERSION}.jar":
                add(files, f"smoke-test/iris-live/{relative}", data)
            elif relative in {"pom.xml", "src/main/java/com/dataai/customer/examples/IrisEvaluationSmokeTest.java"}:
                add(files, f"smoke-test/iris-live/source/{relative}", data)
            else:
                if relative == "run-smoke-test.ps1":
                    text = data.decode("utf-8-sig")
                    text = text.replace(
                        "$packageRoot = Split-Path -Parent $PSScriptRoot",
                        "$packageRoot = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)")
                    data = crlf(text)
                add(files, f"smoke-test/iris-live/{relative}", data)


def add_product_content(files: dict[str, bytes], product: Product, source: dict[str, bytes]) -> None:
    skip_roots = {"LICENSE.md", "COMMERCIAL_LICENSE_TEMPLATE.md", "THIRD_PARTY_NOTICES.md", "manifest.json", "CHECKSUMS.sha256", "PACKAGE_CONTENTS.sha256"}
    for name, data in sorted(source.items()):
        path = PurePosixPath(name)
        if name in skip_roots or name == "README.md" or name.startswith("smoke-test/"):
            continue
        if path.parts[0] in {"listing", "assets", "screenshots", "scripts"}:
            continue
        if path.parts[0] == "lib":
            if path.name.endswith("-sources.jar") or path.name.endswith("-javadoc.jar"):
                add(files, f"platform/maven-libraries/{path.name}", data)
            continue
        if path.parts[0] == "target" and path.suffix == ".jar":
            continue
        if name == "docs/FUNCTION_CATALOG.md":
            add(files, "docs/FUNCTION_CATALOG.md", data)
        elif name == "docs/INSTALLATION_AND_USAGE.md":
            add(files, "docs/PRODUCT_GUIDE.md", data)
        elif path.parts[0] == "docs":
            add(files, f"docs/platform/{PurePosixPath(*path.parts[1:]).as_posix()}", data)
        elif path.parts[0] in {"samples", "sample-data", "data"}:
            add(files, f"samples/{PurePosixPath(*path.parts[1:]).as_posix()}", data)
        elif path.parts[0] == "install":
            add(files, name, data)
        elif product.key == "databricks" and path.parts[0] in {"notebooks", "configs", "sql"}:
            add(files, f"install/{name}", data)
        elif product.key == "iris" and path.parts[0] == "ipm":
            add(files, f"install/{name}", data)
        else:
            add(files, f"platform/{name}", data)

    if source.get("README.md"):
        add(files, "docs/ORIGINAL_PRODUCT_README.md", source["README.md"])


def add_tableau_content(files: dict[str, bytes]) -> None:
    root = REPOSITORY / "Tableau"
    selected = {
        "accelerator/DataAI_ETL_Accelerator.twbx": "install/DataAI_ETL_Accelerator.twbx",
        "sample-data/dataai_tableau_sample.hyper": "install/dataai_tableau_sample.hyper",
        "mapping/TABLEAU_OUTPUT_SCHEMA.md": "docs/TABLEAU_OUTPUT_SCHEMA.md",
        "mapping/FUNCTION_OUTPUTS_FOR_TABLEAU.md": "docs/FUNCTION_OUTPUTS_FOR_TABLEAU.md",
        "README.md": "docs/PRODUCT_GUIDE.md",
    }
    for source_name, target_name in selected.items():
        path = root / source_name
        if not path.is_file():
            raise FileNotFoundError(path)
        add(files, target_name, path.read_bytes())
    for directory in ("examples", "sample-data"):
        for path in sorted((root / directory).rglob("*")):
            if path.is_file():
                prefix = "samples" if directory == "sample-data" else "platform/examples"
                add(files, f"{prefix}/{path.relative_to(root / directory).as_posix()}", path.read_bytes())


def add_nuget_content(files: dict[str, bytes]) -> None:
    package_names = (
        f"Yanbor.DataAI.Etl.Spark.{NUGET_VERSION}.nupkg",
        f"Yanbor.DataAI.Etl.Spark.Runtime.{NUGET_VERSION}.nupkg",
    )
    for name in package_names:
        path = UPLOAD_EVALUATION / name
        if not path.is_file():
            raise FileNotFoundError(path)
        add(files, f"install/{name}", path.read_bytes())
    for path in sorted(NUGET_SMOKE_TEMPLATE.rglob("*")):
        if path.is_file():
            add(files, f"nuget-smoke-test/{path.relative_to(NUGET_SMOKE_TEMPLATE).as_posix()}", path.read_bytes())
    guide = REPOSITORY / "NuGet" / "docs" / "INSTALLATION_AND_USAGE.md"
    catalog = REPOSITORY / "docs" / "FUNCTION_CATALOG.md"
    add(files, "docs/PRODUCT_GUIDE.md", guide.read_bytes())
    add(files, "docs/FUNCTION_CATALOG.md", catalog.read_bytes())


def installation_guide(product: Product) -> str:
    prerequisites = "\n".join(f"- {item}" for item in product.prerequisites)
    steps = "\n".join(f"{index}. {item}" for index, item in enumerate(product.steps, 1))
    return f"""# {product.display}: Customer Evaluation Installation and Usage

This is the customer-ready DataAI ETL evaluation package from Yanbor LLC,
provider of the DataAI product. DataAI runs inside the customer's pipeline; it
is not a hosted service and makes no required DataAI network call.

## Prerequisites

{prerequisites}

## Installation and first verification

{steps}

## Evaluation boundary

- Use only fictional or approved non-production data.
- Review `LICENSE.md`; the standard evaluation is less than 32 consecutive
  calendar days.
- DataAI software is provided AS IS, with no obligations except those
  expressly accepted in a signed commercial agreement or order form.
- Spark, Hadoop, cloud platforms, BI tools, orchestration products, and vendor
  drivers remain customer-provided and governed by their respective terms.
- A successful local smoke test validates the delivered DataAI artifacts. It
  does not claim certification on the customer's external platform.

## Package layout

- `install/`: platform-specific installer or packages, when applicable.
- `lib/`: DataAI JARs required by Spark-based integrations.
- `smoke-test/` or `nuget-smoke-test/`: executable local verification.
- `docs/`: complete function catalog and product-specific guidance.
- `samples/`: fictional evaluation inputs.
- `platform/`: platform-specific examples, notebooks, configuration, POMs, or
  container-review assets.
- `PACKAGE_CONTENTS.sha256`: SHA-256 for every other file in this ZIP.
"""


def package_readme(product: Product) -> str:
    return f"""# DataAI ETL for {product.display} - Customer-Ready Evaluation

DataAI ETL is proprietary, source-available evaluation software from Yanbor
LLC, provider of the DataAI product, built with open-source technologies
including Apache Spark.

Start with `docs/INSTALLATION_AND_USAGE.md`, then run the packaged smoke test.
The package includes the DataAI artifacts required for this integration and
their SHA-256 manifest. External platform runtimes and vendor drivers listed in
the guide are intentionally not bundled.

Source assembly: {product.source_label}.

Evaluation use is governed by `LICENSE.md`. Production, continued use, and
redistribution require written commercial authorization from Yanbor LLC.
DataAI software is provided AS IS and without obligations except those
expressly accepted in a signed agreement.
"""


def create_manifest(product: Product, files: dict[str, bytes]) -> bytes:
    value = {
        "name": f"DataAI ETL for {product.display}",
        "provider": "Yanbor LLC",
        "providerDescription": "provider of the DataAI product",
        "packageVersion": NUGET_VERSION if product.key == "dotnet" else VERSION,
        "packageStatus": "customer-ready-evaluation",
        "evaluationOnly": True,
        "hostedService": False,
        "requiredDataAiNetworkCalls": False,
        "telemetry": False,
        "automaticWrites": False,
        "externalPlatformValidationRequired": True,
        "externalPrerequisites": list(product.prerequisites),
        "smokeTest": "nuget-smoke-test/run-nuget-smoke-test.ps1" if product.key == "dotnet" else "smoke-test/run-smoke-test.ps1",
        "componentsBeforeChecksumManifest": len(files),
    }
    return crlf(json.dumps(value, indent=2, ensure_ascii=False))


def zip_bytes(files: dict[str, bytes], package_folder: str) -> bytes:
    checksum_lines = []
    for name, data in sorted(files.items()):
        checksum_lines.append(f"{hashlib.sha256(data).hexdigest()}  {name}")
    files["PACKAGE_CONTENTS.sha256"] = crlf("\n".join(checksum_lines))

    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name, data in sorted(files.items()):
            info = zipfile.ZipInfo(f"{package_folder}/{name}", ZIP_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            archive.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    return output.getvalue()


def build_product(product: Product) -> tuple[Path, str, int]:
    files: dict[str, bytes] = {}
    source = read_outer_inner(product)
    add(files, "README.md", crlf(package_readme(product)))
    add(files, "LICENSE.md", (REPOSITORY / "LICENSE.md").read_bytes())
    add(files, "COMMERCIAL_LICENSE_TEMPLATE.md", (REPOSITORY / "COMMERCIAL_LICENSE_TEMPLATE.md").read_bytes())
    notices = source.get("THIRD_PARTY_NOTICES.md", (REPOSITORY / "SparkETL" / "THIRD_PARTY_NOTICES.md").read_bytes())
    add(files, "THIRD_PARTY_NOTICES.md", notices)
    add(files, "docs/INSTALLATION_AND_USAGE.md", crlf(installation_guide(product)))

    if product.key == "dotnet":
        add_nuget_content(files)
    else:
        add_common_jars(files, product)
        add_smoke_test(files, product)
        if product.key == "tableau":
            add_tableau_content(files)
            catalog = REPOSITORY / "docs" / "FUNCTION_CATALOG.md"
            add(files, "docs/FUNCTION_CATALOG.md", catalog.read_bytes())
        else:
            add_product_content(files, product, source)
            if "docs/FUNCTION_CATALOG.md" not in files:
                catalog = REPOSITORY / "docs" / "FUNCTION_CATALOG.md"
                add(files, "docs/FUNCTION_CATALOG.md", catalog.read_bytes())

    add(files, "manifest.json", create_manifest(product, files))
    package = DESTINATION / product.output_name
    data = zip_bytes(files, product.package_folder)
    package.write_bytes(data)
    digest = hashlib.sha256(data).hexdigest()
    (DESTINATION / f"{product.output_name}.sha256").write_bytes(
        crlf(f"{digest}  {product.output_name}"))
    return package, digest, len(files)


def write_catalog(results: list[tuple[Product, Path, str, int]]) -> None:
    lines = [
        "# DataAI ETL Customer-Ready Evaluation Packages",
        "",
        "Each ZIP uses the same customer-facing layout, contains its own evaluation license and internal SHA-256 manifest, and includes an executable smoke-test path.",
        "",
        "| Product | ZIP | Files | SHA-256 |",
        "| --- | --- | ---: | --- |",
    ]
    inventory = []
    for product, path, digest, count in results:
        lines.append(f"| {product.display} | `{path.name}` | {count} | `{digest}` |")
        inventory.append({
            "product": product.display,
            "file": path.name,
            "size": path.stat().st_size,
            "sha256": digest,
            "entries": count,
        })
    lines.extend([
        "",
        "These are evaluation packages, not production releases. Review the license inside each ZIP. Java, Spark, vendor platforms, BI applications, orchestration products, and proprietary drivers are external unless a package explicitly contains an installer.",
    ])
    (DESTINATION / "README.md").write_bytes(crlf("\n".join(lines)))
    (DESTINATION / "CUSTOMER_READY_MANIFEST.json").write_bytes(
        crlf(json.dumps({"provider": "Yanbor LLC", "status": "customer-ready-evaluation", "packages": inventory}, indent=2)))
    checksum_lines = [f"{digest}  {path.name}" for _, path, digest, _ in results]
    (DESTINATION / "SHA256SUMS.txt").write_bytes(crlf("\n".join(checksum_lines)))


def main() -> None:
    DESTINATION.mkdir(parents=True, exist_ok=True)
    results = []
    for product in PRODUCTS:
        path, digest, count = build_product(product)
        results.append((product, path, digest, count))
        print(f"Built {path.name}: {count} files, {path.stat().st_size} bytes")
    write_catalog(results)
    print(f"Built {len(results)} customer-ready evaluation ZIPs in {DESTINATION}")


if __name__ == "__main__":
    main()
