
import re
import json
from pathlib import Path
from datetime import datetime, date, timezone
from collections import Counter

import yaml
import hcl2
import requests


# ============================================================
# Configuration
# ============================================================

REPO_ROOT = Path(__file__).resolve().parent.parent

ARGOCD_DIR = REPO_ROOT / "argocd" / "applications"
TERRAFORM_DIR = REPO_ROOT / "terraform"
TERRAFORM_K8S_DIR = REPO_ROOT / "terraform-kubernetes"

REPORTS_DIR = REPO_ROOT / "reports"

JSON_REPORT_PATH = REPORTS_DIR / "eol-report.json"
MARKDOWN_REPORT_PATH = REPORTS_DIR / "eol-report.md"

EOL_API_BASE_URL = "https://endoflife.date/api"

EOL_WARNING_DAYS = 90
EOL_CRITICAL_DAYS = 30

EKS_SUPPORT_TYPE = "STANDARD"

STATUS_ORDER = [
    "EOL",
    "IMMINENT_EOL",
    "APPROACHING_EOL",
    "EXTENDED_SUPPORT",
    "LOOKUP_ERROR",
    "UNKNOWN",
    "SUPPORTED"
]

STATUS_ICONS = {
    "EOL": "🔴",
    "IMMINENT_EOL": "🟠",
    "APPROACHING_EOL": "🟡",
    "EXTENDED_SUPPORT": "🟣",
    "LOOKUP_ERROR": "❌",
    "UNKNOWN": "⚪",
    "SUPPORTED": "🟢"
}


# ============================================================
# Step 1: Dynamic application discovery
# ============================================================

def create_application(name, version, source, file_path):
    return {
        "name": name,
        "version": version,
        "source": source,
        "file": file_path.relative_to(REPO_ROOT).as_posix()
    }


# ============================================================
# Step 1: Discover Argo CD applications
# ============================================================

def extract_argocd_apps():
    applications = []

    for file_path in sorted(ARGOCD_DIR.rglob("*")):

        if file_path.suffix not in (".yaml", ".yml"):
            continue

        with file_path.open(encoding="utf-8") as file:
            documents = list(yaml.safe_load_all(file))

        for document in documents:

            if not isinstance(document, dict):
                continue

            if document.get("kind") != "Application":
                continue

            annotations = (
                document.get("metadata", {})
                .get("annotations", {})
            )

            name = annotations.get(
                "lifecycle.example.com/app-name"
            )

            version = annotations.get(
                "lifecycle.example.com/app-version"
            )

            if name and version:

                applications.append(
                    create_application(
                        name,
                        str(version),
                        "argocd",
                        file_path
                    )
                )

            else:

                print(
                    f"WARNING: Missing lifecycle annotations "
                    f"in {file_path}"
                )

    return applications


# ============================================================
# Step 1: Discover Terraform-managed Helm applications
# ============================================================

def extract_terraform_helm_apps():
    applications = []

    pattern = re.compile(
        r"^[ \t]*#[ \t]*lifecycle:[ \t]*app-name=(\S+)[ \t]*\r?\n"
        r"[ \t]*#[ \t]*lifecycle:[ \t]*app-version=(\S+)",
        re.MULTILINE
    )

    for file_path in sorted(TERRAFORM_K8S_DIR.rglob("*.tf")):

        if ".terraform" in file_path.parts:
            continue

        content = file_path.read_text(encoding="utf-8")

        for match in pattern.finditer(content):

            name, version = match.groups()

            applications.append(
                create_application(
                    name,
                    version,
                    "terraform-helm",
                    file_path
                )
            )

    return applications


# ============================================================
# Step 1: HCL normalization
# Fix for python-hcl2 8.3.0
# ============================================================

def normalize_hcl_string(value):

    if not isinstance(value, str):
        return value

    # Remove surrounding quotation marks preserved
    # by newer versions of python-hcl2.

    if (
        len(value) >= 2
        and value.startswith('"')
        and value.endswith('"')
    ):
        return value[1:-1]

    return value


def normalize_hcl_data(data):

    # Normalize dictionary keys and values.

    if isinstance(data, dict):

        return {
            normalize_hcl_string(key): normalize_hcl_data(value)
            for key, value in data.items()
        }

    # Normalize list elements.

    if isinstance(data, list):

        return [
            normalize_hcl_data(item)
            for item in data
        ]

    # Normalize string values.

    if isinstance(data, str):

        return normalize_hcl_string(data)

    return data


# ============================================================
# Step 1: Discover AWS EKS add-ons
# ============================================================

def extract_eks_addons():
    applications = []

    file_path = TERRAFORM_DIR / "addons.tf"

    with file_path.open(encoding="utf-8") as file:
        terraform_data = hcl2.load(file)

    # Normalize quoted HCL keys and values.

    terraform_data = normalize_hcl_data(terraform_data)

    for resource in terraform_data.get("resource", []):

        addon_resources = resource.get("aws_eks_addon", {})

        for resource_name, attributes in addon_resources.items():

            name = attributes.get("addon_name")
            version = attributes.get("addon_version")

            if name and version:

                applications.append(
                    create_application(
                        name,
                        version,
                        "aws-eks-addon",
                        file_path
                    )
                )

            else:

                print(
                    f"WARNING: Missing name or version "
                    f"for {resource_name}"
                )

    if not applications:
        print("WARNING: No AWS EKS add-ons discovered")

    return applications


# ============================================================
# Step 1: Discover Amazon EKS Kubernetes version
# ============================================================

def extract_eks_version():
    applications = []

    file_path = TERRAFORM_DIR / "variables.tf"

    with file_path.open(encoding="utf-8") as file:
        terraform_data = hcl2.load(file)

    # Normalize quoted HCL keys and values.

    terraform_data = normalize_hcl_data(terraform_data)

    for variable in terraform_data.get("variable", []):

        if "kubernetes_version" not in variable:
            continue

        version = variable["kubernetes_version"].get("default")

        if version:

            applications.append(
                create_application(
                    "amazon-eks",
                    str(version),
                    "aws-eks-cluster",
                    file_path
                )
            )

    if not applications:
        print("WARNING: EKS Kubernetes version not found")

    return applications


# ============================================================
# Step 1: Combine discovered applications
# ============================================================

def discover_applications():
    applications = []

    applications.extend(extract_argocd_apps())
    applications.extend(extract_terraform_helm_apps())
    applications.extend(extract_eks_addons())
    applications.extend(extract_eks_version())

    return applications


# ============================================================
# Step 2: Version normalization
# ============================================================

def normalize_version(version):

    version = str(version).strip()

    # Remove leading v or V.

    version = re.sub(r"^[vV](?=\d)", "", version)

    # Remove AWS EKS build suffix.

    version = re.sub(r"-eksbuild\.\d+$", "", version)

    return version


# ============================================================
# Step 2: endoflife.date API integration
# ============================================================

def fetch_lifecycle_data(product_name):

    url = f"{EOL_API_BASE_URL}/{product_name}.json"

    try:

        response = requests.get(url, timeout=15)

        if response.status_code == 404:

            return {
                "status": "PRODUCT_NOT_FOUND",
                "data": None
            }

        response.raise_for_status()

        data = response.json()

        if not isinstance(data, list):

            return {
                "status": "LOOKUP_ERROR",
                "data": None,
                "error": "Unexpected API response format"
            }

        return {
            "status": "SUCCESS",
            "data": data
        }

    except (requests.RequestException, ValueError) as error:

        return {
            "status": "LOOKUP_ERROR",
            "data": None,
            "error": str(error)
        }


# ============================================================
# Step 2: Release cycle matching
# ============================================================

def find_matching_cycle(version, lifecycle_data):

    normalized_version = normalize_version(version)

    matches = []

    for release in lifecycle_data:

        if not isinstance(release, dict) or "cycle" not in release:
            continue

        cycle = normalize_version(release["cycle"])

        if (
            normalized_version == cycle
            or normalized_version.startswith(cycle + ".")
        ):
            matches.append(release)

    if not matches:
        return None

    # Select the most specific matching release cycle.

    return max(
        matches,
        key=lambda release: len(
            normalize_version(release["cycle"])
        )
    )


# ============================================================
# Step 2: Enrich application inventory with lifecycle data
# ============================================================

def enrich_application(application):

    result = application.copy()

    result["normalized_version"] = normalize_version(
        application["version"]
    )

    result["lifecycle_source"] = None
    result["matched_cycle"] = None
    result["lifecycle_data"] = None

    # AWS-managed add-ons require AWS-specific lifecycle evidence.
    # Upstream EOL does not necessarily mean AWS-managed build EOL.

    if application["source"] == "aws-eks-addon":

        result["lookup_status"] = "AWS_LIFECYCLE_UNVERIFIED"

        return result

    result["lifecycle_source"] = (
        f"{EOL_API_BASE_URL}/{application['name']}.json"
    )

    api_result = fetch_lifecycle_data(application["name"])

    result["lookup_status"] = api_result["status"]

    if api_result["status"] != "SUCCESS":

        if "error" in api_result:
            result["error"] = api_result["error"]

        return result

    matching_cycle = find_matching_cycle(
        application["version"],
        api_result["data"]
    )

    if matching_cycle is None:

        result["lookup_status"] = "CYCLE_NOT_FOUND"

        return result

    result["lookup_status"] = "CYCLE_FOUND"
    result["matched_cycle"] = matching_cycle["cycle"]
    result["lifecycle_data"] = matching_cycle

    return result


# ============================================================
# Step 3: Lifecycle date parsing
# ============================================================

def parse_lifecycle_date(value):

    if not isinstance(value, str):
        return None

    try:

        return date.fromisoformat(value)

    except ValueError:

        return None


# ============================================================
# Step 3: Classify remaining days until EOL
# ============================================================

def classify_remaining_days(days_remaining):

    if days_remaining <= 0:
        return "EOL"

    if days_remaining <= EOL_CRITICAL_DAYS:
        return "IMMINENT_EOL"

    if days_remaining <= EOL_WARNING_DAYS:
        return "APPROACHING_EOL"

    return "SUPPORTED"


# ============================================================
# Step 3: Lifecycle status evaluation
# ============================================================

def evaluate_lifecycle(application):

    result = application.copy()

    today = datetime.now(timezone.utc).date()

    result["lifecycle_status"] = "UNKNOWN"
    result["eol_date"] = None
    result["extended_support_date"] = None
    result["effective_eol_date"] = None
    result["days_until_eol"] = None
    result["latest_version_in_cycle"] = None
    result["status_reason"] = None
    result["evaluated_on"] = today.isoformat()

    lookup_status = application["lookup_status"]

    # --------------------------------------------------------
    # Handle unsuccessful lifecycle lookups
    # --------------------------------------------------------

    if lookup_status == "PRODUCT_NOT_FOUND":

        result["status_reason"] = (
            "Product not covered by endoflife.date"
        )

        return result

    if lookup_status == "CYCLE_NOT_FOUND":

        result["status_reason"] = (
            "Declared release cycle not found"
        )

        return result

    if lookup_status == "AWS_LIFECYCLE_UNVERIFIED":

        result["status_reason"] = (
            "AWS-managed add-on lifecycle has not been verified"
        )

        return result

    if lookup_status == "LOOKUP_ERROR":

        result["lifecycle_status"] = "LOOKUP_ERROR"

        result["status_reason"] = application.get(
            "error",
            "Lifecycle API lookup failed"
        )

        return result

    if lookup_status != "CYCLE_FOUND":

        result["status_reason"] = "Unexpected lookup status"

        return result

    # --------------------------------------------------------
    # Retrieve lifecycle information
    # --------------------------------------------------------

    lifecycle_data = application["lifecycle_data"]

    eol_value = lifecycle_data.get("eol")
    extended_value = lifecycle_data.get("extendedSupport")

    result["latest_version_in_cycle"] = lifecycle_data.get(
        "latest"
    )

    eol_date = parse_lifecycle_date(eol_value)
    extended_date = parse_lifecycle_date(extended_value)

    if eol_date:

        result["eol_date"] = eol_date.isoformat()

    if extended_date:

        result["extended_support_date"] = (
            extended_date.isoformat()
        )

    # --------------------------------------------------------
    # Determine applicable support policy
    # --------------------------------------------------------

    use_extended_support = (
        application["source"] == "aws-eks-cluster"
        and EKS_SUPPORT_TYPE == "EXTENDED"
    )

    effective_eol_date = eol_date

    if use_extended_support and extended_date:

        effective_eol_date = extended_date

    if effective_eol_date:

        result["effective_eol_date"] = (
            effective_eol_date.isoformat()
        )

        result["days_until_eol"] = (
            effective_eol_date - today
        ).days

    # --------------------------------------------------------
    # Handle applicable extended support
    # --------------------------------------------------------

    standard_support_ended = (
        eol_value is True
        or (eol_date is not None and today >= eol_date)
    )

    if use_extended_support and standard_support_ended:

        if extended_date and today < extended_date:

            result["lifecycle_status"] = "EXTENDED_SUPPORT"

            result["status_reason"] = (
                "Standard support ended; "
                "extended support remains active"
            )

            return result

        if extended_date and today >= extended_date:

            result["lifecycle_status"] = "EOL"

            result["status_reason"] = (
                "Extended support deadline reached"
            )

            return result

        if extended_value is True:

            result["lifecycle_status"] = "EOL"
            result["effective_eol_date"] = None
            result["days_until_eol"] = None

            result["status_reason"] = (
                "Extended support has ended; "
                "deadline not specified"
            )

            return result

        if extended_value is False:

            result["lifecycle_status"] = "EXTENDED_SUPPORT"
            result["effective_eol_date"] = None
            result["days_until_eol"] = None

            result["status_reason"] = (
                "Extended support is active; "
                "deadline not specified"
            )

            return result

        result["effective_eol_date"] = None
        result["days_until_eol"] = None

        result["status_reason"] = (
            "Extended support information unavailable"
        )

        return result

    # --------------------------------------------------------
    # Handle date-based EOL values
    # --------------------------------------------------------

    if effective_eol_date:

        days_remaining = result["days_until_eol"]

        result["lifecycle_status"] = (
            classify_remaining_days(days_remaining)
        )

        if days_remaining <= 0:

            result["status_reason"] = (
                "Applicable support deadline reached"
            )

        else:

            result["status_reason"] = (
                f"{days_remaining} days until support ends"
            )

        return result

    # --------------------------------------------------------
    # Handle Boolean EOL values
    # --------------------------------------------------------

    if eol_value is True:

        result["lifecycle_status"] = "EOL"

        result["status_reason"] = (
            "Release cycle is marked as end of life"
        )

    elif eol_value is False:

        result["lifecycle_status"] = "SUPPORTED"

        result["status_reason"] = (
            "Release cycle is supported; "
            "EOL date not specified"
        )

    else:

        result["status_reason"] = (
            "Missing or invalid lifecycle information"
        )

    return result


# ============================================================
# Step 4: Lifecycle summary
# ============================================================

def generate_summary(results):

    counts = Counter(
        application["lifecycle_status"]
        for application in results
    )

    return {
        status: counts.get(status, 0)
        for status in STATUS_ORDER
    }


# ============================================================
# Step 4: Sort applications by lifecycle status
# ============================================================

def sort_applications(results):

    def sort_key(application):

        status = application["lifecycle_status"]

        priority = (
            STATUS_ORDER.index(status)
            if status in STATUS_ORDER
            else len(STATUS_ORDER)
        )

        days = application.get("days_until_eol")

        if days is None:
            days = float("inf")

        return priority, days, application["name"]

    return sorted(results, key=sort_key)


# ============================================================
# Step 4: Markdown formatting helpers
# ============================================================

def markdown_cell(value):

    if value is None:
        return "—"

    return (
        str(value)
        .replace("|", r"\|")
        .replace("\r", " ")
        .replace("\n", " ")
    )


def format_days_remaining(days):

    if days is None:
        return "Unknown"

    if days < 0:
        return f"{abs(days)} days overdue"

    if days == 0:
        return "Deadline reached today"

    return f"{days} days remaining"


def format_lifecycle_source(application):

    source = application.get("lifecycle_source")

    if application["lookup_status"] == "PRODUCT_NOT_FOUND":
        return "Product not covered"

    if application["lookup_status"] == "LOOKUP_ERROR":
        return "Lookup failed"

    if not source:
        return "Not available"

    return f"[Lifecycle API]({source})"


# ============================================================
# Step 4: JSON report generation
# ============================================================

def generate_json_report(results):

    REPORTS_DIR.mkdir(parents=True, exist_ok=True)

    summary = generate_summary(results)

    total = len(results)

    evaluated = sum(
        application["lifecycle_status"]
        not in ("UNKNOWN", "LOOKUP_ERROR")
        for application in results
    )

    coverage = (
        round(evaluated / total * 100, 2)
        if total else 0
    )

    report = {
        "generated_at": datetime.now(
            timezone.utc
        ).isoformat(),

        "scope": "Git-declared application versions",

        "configuration": {
            "warning_days": EOL_WARNING_DAYS,
            "critical_days": EOL_CRITICAL_DAYS,
            "eks_support_type": EKS_SUPPORT_TYPE
        },

        "total_applications": total,

        "evaluated_applications": evaluated,

        "lifecycle_coverage_percent": coverage,

        "summary": summary,

        "applications": sort_applications(results)
    }

    JSON_REPORT_PATH.write_text(
        json.dumps(
            report,
            indent=2,
            ensure_ascii=False
        ) + "\n",
        encoding="utf-8"
    )

    return JSON_REPORT_PATH


# ============================================================
# Step 4: Markdown report generation
# ============================================================

def generate_markdown_report(results):

    REPORTS_DIR.mkdir(parents=True, exist_ok=True)

    today = datetime.now(timezone.utc).date()

    summary = generate_summary(results)

    sorted_results = sort_applications(results)

    total = len(results)

    evaluated = sum(
        application["lifecycle_status"]
        not in ("UNKNOWN", "LOOKUP_ERROR")
        for application in results
    )

    coverage = (
        round(evaluated / total * 100, 2)
        if total else 0
    )

    lines = []

    # --------------------------------------------------------
    # Report header
    # --------------------------------------------------------

    lines.append("# EOL Dashboard")
    lines.append("")

    lines.append(
        "This report is automatically generated by "
        "the EOL detection mechanism."
    )

    lines.append("")

    lines.append(f"**Last scan:** {today.isoformat()}")
    lines.append("")

    lines.append(f"**Total applications:** {total}")
    lines.append("")

    lines.append(
        f"**Lifecycle coverage:** "
        f"{evaluated}/{total} ({coverage}%)"
    )

    lines.append("")

    lines.append(
        f"**EKS support policy:** {EKS_SUPPORT_TYPE}"
    )

    lines.append("")

    # --------------------------------------------------------
    # Lifecycle summary
    # --------------------------------------------------------

    lines.append("## Lifecycle Summary")
    lines.append("")

    lines.append("| Lifecycle status | Count |")
    lines.append("|---|---:|")

    for status in STATUS_ORDER:

        icon = STATUS_ICONS.get(status, "")

        count = summary.get(status, 0)

        lines.append(
            f"| {icon} {status} | {count} |"
        )

    lines.append("")

    # --------------------------------------------------------
    # Applications requiring lifecycle attention
    # --------------------------------------------------------

    lines.append("## Applications Requiring Attention")
    lines.append("")

    attention_statuses = {
        "EOL",
        "IMMINENT_EOL",
        "APPROACHING_EOL",
        "EXTENDED_SUPPORT"
    }

    attention_apps = [
        application
        for application in sorted_results
        if application["lifecycle_status"]
        in attention_statuses
    ]

    if not attention_apps:

        lines.append(
            "No known lifecycle deadlines currently "
            "require attention."
        )

    else:

        lines.append(
            "| Application | Declared version | Status | "
            "Support deadline | Time remaining |"
        )

        lines.append("|---|---|---|---|---|")

        for application in attention_apps:

            status = application["lifecycle_status"]

            icon = STATUS_ICONS.get(status, "")

            lines.append(
                f"| {markdown_cell(application['name'])} "
                f"| {markdown_cell(application['version'])} "
                f"| {icon} {status} "
                f"| {markdown_cell(application['effective_eol_date'])} "
                f"| {format_days_remaining(application['days_until_eol'])} |"
            )

    lines.append("")

    # --------------------------------------------------------
    # Unknown lifecycle information
    # --------------------------------------------------------

    lines.append("## Unverified Lifecycle Information")
    lines.append("")

    unknown_apps = [
        application
        for application in sorted_results
        if application["lifecycle_status"]
        in ("UNKNOWN", "LOOKUP_ERROR")
    ]

    if not unknown_apps:

        lines.append(
            "Lifecycle information was evaluated "
            "for all discovered applications."
        )

    else:

        lines.append(
            "> Missing lifecycle information does not "
            "mean that an application is supported."
        )

        lines.append("")

        lines.append(
            "| Application | Declared version | Reason |"
        )

        lines.append("|---|---|---|")

        for application in unknown_apps:

            lines.append(
                f"| {markdown_cell(application['name'])} "
                f"| {markdown_cell(application['version'])} "
                f"| {markdown_cell(application['status_reason'])} |"
            )

    lines.append("")

    # --------------------------------------------------------
    # Complete application inventory
    # --------------------------------------------------------

    lines.append("## Complete Application Inventory")
    lines.append("")

    lines.append(
        "| Application | Declared version | Release cycle | "
        "Lifecycle status | Support deadline | "
        "Latest version in cycle | Lifecycle source |"
    )

    lines.append("|---|---|---|---|---|---|---|")

    for application in sorted_results:

        status = application["lifecycle_status"]

        icon = STATUS_ICONS.get(status, "")

        lines.append(
            f"| {markdown_cell(application['name'])} "
            f"| {markdown_cell(application['version'])} "
            f"| {markdown_cell(application['matched_cycle'])} "
            f"| {icon} {status} "
            f"| {markdown_cell(application['effective_eol_date'])} "
            f"| {markdown_cell(application['latest_version_in_cycle'])} "
            f"| {format_lifecycle_source(application)} |"
        )

    lines.append("")

    # --------------------------------------------------------
    # Application configuration sources
    # --------------------------------------------------------

    lines.append("## Configuration Sources")
    lines.append("")

    lines.append(
        "| Application | Management method | Repository file |"
    )

    lines.append("|---|---|---|")

    for application in sorted_results:

        lines.append(
            f"| {markdown_cell(application['name'])} "
            f"| {markdown_cell(application['source'])} "
            f"| `{markdown_cell(application['file'])}` |"
        )

    lines.append("")

    # --------------------------------------------------------
    # Lifecycle status definitions
    # --------------------------------------------------------

    lines.append("## Lifecycle Status Definitions")
    lines.append("")

    lines.append("| Status | Definition |")
    lines.append("|---|---|")

    lines.append(
        "| 🔴 EOL | Applicable support deadline reached "
        "or exceeded |"
    )

    lines.append(
        f"| 🟠 IMMINENT_EOL | "
        f"1–{EOL_CRITICAL_DAYS} days until EOL |"
    )

    lines.append(
        f"| 🟡 APPROACHING_EOL | "
        f"{EOL_CRITICAL_DAYS + 1}–{EOL_WARNING_DAYS} "
        f"days until EOL |"
    )

    lines.append(
        "| 🟣 EXTENDED_SUPPORT | "
        "Applicable extended support is active |"
    )

    lines.append(
        "| ❌ LOOKUP_ERROR | "
        "Lifecycle information retrieval failed |"
    )

    lines.append(
        "| ⚪ UNKNOWN | "
        "Lifecycle status could not be established |"
    )

    lines.append(
        f"| 🟢 SUPPORTED | "
        f"Supported with no known deadline or more than "
        f"{EOL_WARNING_DAYS} days until EOL |"
    )

    lines.append("")

    # --------------------------------------------------------
    # Scope and limitations
    # --------------------------------------------------------

    lines.append("## Scope and Limitations")
    lines.append("")

    lines.append(
        "- This report evaluates versions declared in Git."
    )

    lines.append(
        "- No live Kubernetes cluster is queried."
    )

    lines.append(
        "- Configuration drift detection is outside the scope."
    )

    lines.append(
        "- AWS-managed add-on lifecycle information "
        "requires separate verification."
    )

    lines.append(
        "- Applications not covered by the lifecycle "
        "datasource are classified as UNKNOWN."
    )

    lines.append(
        "- The latest version in a release cycle "
        "is not necessarily the latest supported release."
    )

    lines.append(
        "- Version update proposals are managed separately "
        "by Renovate."
    )

    lines.append("")

    lines.append("---")
    lines.append("")

    lines.append(
        "*Automatically generated by the EOL detection mechanism.*"
    )

    MARKDOWN_REPORT_PATH.write_text(
        "\n".join(lines) + "\n",
        encoding="utf-8"
    )

    return MARKDOWN_REPORT_PATH


# ============================================================
# Main execution
# ============================================================

def main():

    applications = discover_applications()

    print("\nApplication Inventory")
    print("=" * 70)

    print(
        f"Total discovered applications: "
        f"{len(applications)}"
    )

    results = []

    for application in applications:

        print(
            f"Checking {application['name']} "
            f"({application['version']})..."
        )

        enriched_application = enrich_application(
            application
        )

        evaluated_application = evaluate_lifecycle(
            enriched_application
        )

        results.append(evaluated_application)

    # --------------------------------------------------------
    # Print detailed lifecycle results
    # --------------------------------------------------------

    print("\nLifecycle Evaluation Results")
    print("=" * 70)

    print(json.dumps(results, indent=2))

    # --------------------------------------------------------
    # Print lifecycle summary
    # --------------------------------------------------------

    print("\nLifecycle Summary")
    print("=" * 70)

    summary = generate_summary(results)

    for status, count in summary.items():

        if count > 0:
            print(f"{status}: {count}")

    print("=" * 70)

    print(
        f"Total scanned applications: {len(results)}"
    )

    # --------------------------------------------------------
    # Generate persistent reports
    # --------------------------------------------------------

    json_report = generate_json_report(results)

    markdown_report = generate_markdown_report(results)

    print("\nGenerated Reports")
    print("=" * 70)

    print(
        f"JSON report: "
        f"{json_report.relative_to(REPO_ROOT).as_posix()}"
    )

    print(
        f"Markdown report: "
        f"{markdown_report.relative_to(REPO_ROOT).as_posix()}"
    )

    print("=" * 70)

    print("EOL detection completed successfully.")


if __name__ == "__main__":
    main()
