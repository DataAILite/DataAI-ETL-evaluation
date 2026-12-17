#!/usr/bin/env python3
"""Validate the complete customer-ready evaluation package set."""

from __future__ import annotations

import hashlib
import io
import json
import re
import zipfile
from pathlib import Path, PurePosixPath

from build_customer_ready_packages import DESTINATION, PRODUCTS


REQUIRED_COMMON = {
    "README.md",
    "LICENSE.md",
    "COMMERCIAL_LICENSE_TEMPLATE.md",
    "THIRD_PARTY_NOTICES.md",
    "manifest.json",
    "docs/INSTALLATION_AND_USAGE.md",
    "docs/FUNCTION_CATALOG.md",
    "PACKAGE_CONTENTS.sha256",
}


def validate_zip(product) -> dict[str, object]:
    package = DESTINATION / product.output_name
    sidecar = DESTINATION / f"{product.output_name}.sha256"
    assert package.is_file() and sidecar.is_file(), f"Missing package or sidecar: {product.output_name}"
    actual = hashlib.sha256(package.read_bytes()).hexdigest()
    expected = sidecar.read_text(encoding="utf-8-sig").split()[0]
    assert actual == expected, f"Outer checksum mismatch: {product.output_name}"

    with zipfile.ZipFile(package) as archive:
        assert archive.testzip() is None, f"Corrupt archive member: {product.output_name}"
        all_names = {entry.filename for entry in archive.infolist() if not entry.is_dir()}
        prefix = product.package_folder + "/"
        assert all(name.startswith(prefix) for name in all_names), f"Inconsistent root folder: {product.output_name}"
        names = {name.removeprefix(prefix) for name in all_names}
        required = set(REQUIRED_COMMON)
        if product.key == "dotnet":
            required.update({
                "install/Yanbor.DataAI.Etl.Spark.0.1.0-evaluation.1.nupkg",
                "install/Yanbor.DataAI.Etl.Spark.Runtime.0.1.0-evaluation.1.nupkg",
                "nuget-smoke-test/run-nuget-smoke-test.ps1",
            })
            required.discard("docs/FUNCTION_CATALOG.md")
            required.add("docs/FUNCTION_CATALOG.md")
        else:
            required.update({
                "smoke-test/run-smoke-test.ps1",
                "smoke-test/dataai-customer-ready-smoke-test-0.1.0-SNAPSHOT.jar",
                "lib/dataai-spark-api-0.1.0-SNAPSHOT.jar",
                "lib/dataai-spark-quality-0.1.0-SNAPSHOT.jar",
                "lib/dataai-spark-core-0.1.0-SNAPSHOT.jar",
                "lib/dataai-spark-functions-0.1.0-SNAPSHOT.jar",
                "lib/dataai-spark-cli-0.1.0-SNAPSHOT.jar",
            })
        if product.key == "iris":
            required.update({
                "lib/dataai-spark-iris-0.1.0-SNAPSHOT.jar",
                "smoke-test/iris-live/run-smoke-test.ps1",
                "smoke-test/iris-live/setup-evaluation.sql",
                "smoke-test/iris-live/dataai-iris-evaluation-smoke-test-0.1.0-SNAPSHOT.jar",
            })
        if product.key == "tableau":
            required.update({
                "lib/dataai-spark-tableau-0.1.0-SNAPSHOT.jar",
                "install/DataAI_ETL_Accelerator.twbx",
                "install/dataai_tableau_sample.hyper",
            })
        if product.key == "alteryx":
            required.add("install/DataAI_ETL_Alteryx_2026_1_Evaluation.yxi")
        missing = required - names
        assert not missing, f"{product.output_name} is missing {sorted(missing)}"

        manifest = json.loads(archive.read(prefix + "manifest.json").decode("utf-8-sig"))
        assert manifest["packageStatus"] == "customer-ready-evaluation"
        assert manifest["evaluationOnly"] is True
        assert manifest["hostedService"] is False
        assert manifest["requiredDataAiNetworkCalls"] is False
        assert manifest["telemetry"] is False

        license_text = archive.read(prefix + "LICENSE.md").decode("utf-8-sig")
        assert "PolyForm Free Trial" in license_text and "Yanbor LLC" in license_text
        guide = archive.read(prefix + "docs/INSTALLATION_AND_USAGE.md").decode("utf-8-sig")
        assert "less than 32 consecutive" in guide and "AS IS" in guide

        checksum_lines = archive.read(prefix + "PACKAGE_CONTENTS.sha256").decode("utf-8-sig").splitlines()
        checksums = {}
        for line in checksum_lines:
            digest, name = line.split("  ", 1)
            checksums[name] = digest
        expected_names = names - {"PACKAGE_CONTENTS.sha256"}
        assert checksums.keys() == expected_names, f"Incomplete internal manifest: {product.output_name}"
        for name, digest in checksums.items():
            data = archive.read(prefix + name)
            assert hashlib.sha256(data).hexdigest() == digest, f"Inner checksum mismatch: {name}"

        for name in names:
            path = PurePosixPath(name)
            assert not path.is_absolute() and ".." not in path.parts, f"Unsafe path: {name}"
            if name.lower().endswith((".md", ".json", ".ps1", ".sql", ".xml", ".cs", ".csproj")):
                data = archive.read(prefix + name)
                assert b"\n" not in data.replace(b"\r\n", b""), f"Non-CRLF text: {name}"
                text = data.decode("utf-8-sig")
                secret_patterns = (
                    r"gh[opsu]_[A-Za-z0-9]{20,}",
                    r"AKIA[0-9A-Z]{16}",
                    r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
                    r'(?i)"(?:password|token|secret)"\s*:\s*"(?!<|\$\{|%|ENV|REDACTED|CHANGEME)[^"]{8,}"',
                )
                assert not any(re.search(pattern, text) for pattern in secret_patterns), f"Potential embedded secret: {name}"

            if name.lower().endswith((".jar", ".nupkg", ".twbx", ".yxi")):
                data = archive.read(prefix + name)
                with zipfile.ZipFile(io.BytesIO(data)) as nested:
                    assert nested.testzip() is None, f"Corrupt nested archive: {name}"
                    members = {entry.filename for entry in nested.infolist() if not entry.is_dir()}
                if name == "smoke-test/dataai-customer-ready-smoke-test-0.1.0-SNAPSHOT.jar":
                    assert "com/dataai/customer/ready/DataAiCustomerReadySmokeTest.class" in members
                if name == "smoke-test/iris-live/dataai-iris-evaluation-smoke-test-0.1.0-SNAPSHOT.jar":
                    assert "com/dataai/customer/examples/IrisEvaluationSmokeTest.class" in members
                if name == "install/DataAI_ETL_Accelerator.twbx":
                    assert any(member.lower().endswith(".twb") for member in members)
                    assert any(member.lower().endswith(".hyper") for member in members)
                if name == "install/DataAI_ETL_Alteryx_2026_1_Evaluation.yxi":
                    assert "Config.xml" in members

        assert not any("intersystems-jdbc" in name.lower() and name.lower().endswith(".jar") for name in names)
        assert not any(
            name.lower().endswith(".jar")
            and ("spark-sql" in PurePosixPath(name).name.lower() or "hadoop-" in PurePosixPath(name).name.lower())
            for name in names
        ), f"Spark/Hadoop runtime JAR was bundled: {product.output_name}"
    return {"file": package.name, "sha256": actual, "size": package.stat().st_size}


def main() -> None:
    results = [validate_zip(product) for product in PRODUCTS]
    sums = (DESTINATION / "SHA256SUMS.txt").read_text(encoding="utf-8-sig").splitlines()
    assert len(sums) == len(PRODUCTS)
    aggregate = {line.split("  ", 1)[1]: line.split("  ", 1)[0] for line in sums}
    for result in results:
        assert aggregate[result["file"]] == result["sha256"]
    catalog = json.loads((DESTINATION / "CUSTOMER_READY_MANIFEST.json").read_text(encoding="utf-8-sig"))
    assert len(catalog["packages"]) == len(PRODUCTS)
    print(f"Validated {len(results)} customer-ready evaluation ZIPs and all internal and outer checksums.")


if __name__ == "__main__":
    main()
