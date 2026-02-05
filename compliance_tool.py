# /// script
# requires-python = ">=3.11"
# dependencies = [
#     "scancode-toolkit",
#     "requests",
# ]
# ///

import json
import subprocess
import sys
from pathlib import Path

import requests

def fetch_license_template(spdx_id):
    """Downloads the official license text from the SPDX API."""
    url = f"https://spdx.org/licenses/{spdx_id}.json"
    response = requests.get(url)
    if response.status_code == 200:
        # returns the full 'licenseText' field from the SPDX JSON
        return response.json().get("licenseText")
    else:
        print(f"⚠️ Could not fetch template for {spdx_id}")
        return None

def evaluate_compliance(detected_licenses):
    """
    Pure logic: Takes a list of licenses and returns (recommendation, commercial_allowed, blockers).
    """
    recommendation = "Apache-2.0"
    commercial_allowed = True
    blockers = []

    # Normalize to lowercase for easier matching
    normalized = [l.lower() for l in detected_licenses]

    # Check for Viral/Strong Copyleft (AGPL/GPL)
    if any("agpl" in l for l in normalized):
        recommendation = "AGPL-3.0"
        commercial_allowed = False
    elif any("gpl" in l for l in normalized):
        recommendation = "GPL-3.0"
        commercial_allowed = False
        
    # Collect blockers for commercial release
    if not commercial_allowed:
        blockers = [l for l in detected_licenses if any(v in l.lower() for v in ["gpl", "agpl"])]

    return recommendation, commercial_allowed, blockers

def run_scancode(target_path):
    """Runs the actual shell command to scan the project."""
    output_file = "results.json"
    subprocess.run(
        ["scancode", "-l", "--json-pp", output_file, target_path],
        check=True, capture_output=True
    )
    return output_file

def main():
    target = sys.argv[1] if len(sys.argv) > 1 else "."
    apply_fix = "--apply" in sys.argv

    # 1. Scan
    results_path = run_scancode(target)
    
    # 2. Parse
    with open(results_path) as f:
        data = json.load(f)
    
    detected = set()
    for file in data.get('files', []):
        for entry in file.get('license_expressions', []):
            detected.add(entry)

    # 3. Evaluate
    rec, comm_ok, blockers = evaluate_compliance(list(detected))

    # 4. Output (simplified for brevity)
    print(f"Recommended License: {rec}")
    print(f"Commercial Release Possible: {comm_ok}")
    if blockers:
        print(f"Blockers: {', '.join(blockers)}")

if __name__ == "__main__":
    main()