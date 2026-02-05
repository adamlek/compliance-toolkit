# /// script
# requires-python = ">=3.11"
# dependencies = ["scancode-toolkit", "requests"]
# ///

import json
import subprocess
import sys
import requests
from datetime import datetime

# 1. CORE LOGIC (Testable)

def evaluate_compliance(detected_licenses):
    """Determines recommendation and commercial viability."""
    recommendation = "Apache-2.0"
    commercial_allowed = True
    blockers = []

    # Use 'lic' instead of 'l'
    normalized = [lic.lower() for lic in detected_licenses]
    
    if any("agpl" in lic for lic in normalized):
        recommendation = "AGPL-3.0-only"
        commercial_allowed = False
    elif any("gpl" in lic for lic in normalized):
        recommendation = "GPL-3.0-only"
        commercial_allowed = False
        
    if not commercial_allowed:
        # Use 'lic' here too
        blockers = [lic for lic in detected_licenses if any(v in lic.lower() for v in ["gpl", "agpl"])]
        
    return recommendation, commercial_allowed, blockers

# 2. EXTERNAL ACTIONS...

def fetch_license_text(spdx_id):
    """Downloads official text from SPDX."""
    print(f"🌐 Fetching {spdx_id} text from SPDX...")
    url = f"https://spdx.org/licenses/{spdx_id}.json"
    try:
        response = requests.get(url, timeout=10)
        return response.json().get("licenseText")
    except Exception as e:
        print(f"❌ Error fetching license: {e}")
        return None

def apply_license(spdx_id, org_name):
    """The 'Easiest Way': Fetches, formats, and writes the file."""
    raw_text = fetch_license_text(spdx_id)
    if not raw_text:
        return

    year = str(datetime.now().year)
    # Standard SPDX placeholders
    final_text = raw_text.replace("<year>", year).replace("[year]", year)
    final_text = final_text.replace("<copyright holders>", org_name).replace("[name of copyright owner]", org_name)

    with open("LICENSE", "w") as f:
        f.write(final_text)
    print(f"💾 Created LICENSE file using {spdx_id} template.")

def setup_github_action(target_path, org_repo_path):
    """
    Automatically creates the .github/workflows/compliance.yml file
    in the target repository.
    """
    workflow_dir = Path(target_path) / ".github" / "workflows"
    workflow_dir.mkdir(parents=True, exist_ok=True)
    
    workflow_content = f"""name: Open Source Readiness
on: [pull_request, workflow_dispatch]

jobs:
  compliance-check:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - name: Run Org Compliance Tool
        uses: {org_repo_path}/.github/actions/license-check@main
        with:
          apply_fix: 'false'
"""
    
    workflow_file = workflow_dir / "compliance.yml"
    with open(workflow_file, "w") as f:
        f.write(workflow_content)
    
    print(f"✨ Successfully installed compliance workflow to {workflow_file}")
    print("🚀 Next step: Commit and push this file to activate automatic checks.")

# 3. MAIN SCRIPT LOGIC
def main():
    target = sys.argv[1] if len(sys.argv) > 1 else "."
    apply_fix = "--apply" in sys.argv
    org_name = "Your Org Name"

    # Run ScanCode
    subprocess.run(["scancode", "-l", "--json-pp", "results.json", target], capture_output=True)
    
    with open("results.json") as f:
        detected = {e for file in json.load(f).get('files', []) for e in file.get('license_expressions', [])}

    rec, comm_ok, blockers = evaluate_compliance(list(detected))

    print(f"\nRecommendation: {rec}")
    print(f"Commercial Release Possible: {'✅' if comm_ok else '❌'}")
    if blockers: 
        print(f"Hinderers: {', '.join(blockers)}")

    if "--setup" in sys.argv:
        # Change 'your-org/compliance-toolkit' to your actual repo name
        setup_github_action(target, "your-org/compliance-toolkit")
        sys.exit(0)

    if apply_fix:
        apply_license(rec, org_name)

if __name__ == "__main__":
    main()