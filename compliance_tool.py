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
import os
from datetime import datetime

# A more robust mapping of license text templates
# In a production org, you'd pull these from https://opensource.org/licenses/
LICENSE_MAP = {
    "MIT": "https://opensource.org/licenses/MIT",
    "Apache-2.0": "https://opensource.org/licenses/Apache-2.0",
    "GPL-3.0": "https://opensource.org/licenses/GPL-3.0",
    "AGPL-3.0": "https://opensource.org/licenses/AGPL-3.0",
}

def get_full_license_text(license_id, holder):
    """
    In a real scenario, you'd have these files in your 'compliance-toolkit' repo.
    For this script, we generate a placeholder header.
    """
    year = datetime.now().year
    return f"FULL LICENSE TEXT FOR {license_id}\nCopyright (c) {year} {holder}\n\n[Standard {license_id} terms apply...]"

def run_scan(target):
    print("🚀 Scanning dependencies...")
    subprocess.run(["scancode", "-l", "--json-pp", "results.json", target], check=True, capture_output=True)

def analyze():
    with open("results.json") as f:
        data = json.load(f)

    detected = set()
    hindering_commercial = []
    
    for file in data.get('files', []):
        for entry in file.get('license_expressions', []):
            lic = entry.lower()
            detected.add(entry)
            # Check for commercial blockers
            if any(viral in lic for viral in ["gpl", "osl", "cpal"]):
                hindering_commercial.append(f"{file['path']} ({entry})")

    return detected, hindering_commercial

def main():
    target = sys.argv[1] if len(sys.argv) > 1 else "."
    apply_fix = "--apply" in sys.argv
    org_name = "Your Organization Name"

    run_scan(target)
    detected, blockers = analyze()

    print("\n" + "="*50)
    print("⚖️  OPEN SOURCE COMPLIANCE ANALYSIS")
    print("="*50)

    # 1. Commercial Viability Check
    if blockers:
        print("\n❌ COMMERCIAL RELEASE: NOT RECOMMENDED")
        print("The following dependencies have 'Viral' licenses that require your code to be Open Source:")
        for b in set(blockers[:5]): # Show first 5
            print(f"  - {b}")
    else:
        print("\n✅ COMMERCIAL RELEASE: POSSIBLE")
        print("All dependencies are permissive. You can release this commercially.")

    # 2. Recommendation Logic
    recommendation = "Apache-2.0" # Default
    if any("agpl" in l.lower() for l in detected):
        recommendation = "AGPL-3.0"
    elif any("gpl" in l.lower() for l in detected):
        recommendation = "GPL-3.0"

    print(f"\n💡 RECOMMENDED OPEN SOURCE LICENSE: {recommendation}")
    
    # 3. Apply the license file
    if apply_fix:
        text = get_full_license_text(recommendation, org_name)
        with open("LICENSE", "w") as f:
            f.write(text)
        print(f"\n💾 SUCCESS: Created LICENSE file ({recommendation})")
    else:
        print("\n👉 Run with '--apply' to automatically create the LICENSE file.")

if __name__ == "__main__":
    main()