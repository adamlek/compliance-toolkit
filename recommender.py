import json
import sys

def analyze():
    try:
        with open('results.json') as f:
            data = json.load(f)
    except FileNotFoundError:
        print("Error: Scan results not found.")
        return

    detected = set()
    for file in data.get('files', []):
        for entry in file.get('license_expressions', []):
            detected.add(entry)

    print("# 📜 Open Source Release Report\n")
    print(f"**Detected Licenses in Dependencies:** {', '.join(detected) if detected else 'None found'}\n")
    print("---")
    print("### 💡 Recommendation")

    # Recommendation Logic
    if any(x for x in detected if "gpl" in x.lower() and "lgpl" not in x.lower()):
        print("🚨 **Strong Copyleft Detected:** Your project uses GPL-licensed code. To comply easily, we recommend releasing your project under the **GNU GPL v3.0**.")
    elif any(x for x in detected if "lgpl" in x.lower()):
        print("⚖️ **Weak Copyleft Detected:** You are using LGPL libraries. You can release under **MIT or Apache 2.0**, but remember that any modifications to the library files themselves must remain LGPL.")
    elif "mpl" in str(detected).lower():
        print("⚖️ **File-level Copyleft:** You have Mozilla Public License code. You can use **Apache 2.0**, but keep MPL code in separate files.")
    else:
        print("✅ **Permissive Environment:** No restrictive licenses found. We recommend **Apache-2.0** for its patent protection, or **MIT** for maximum simplicity.")

if __name__ == "__main__":
    analyze()