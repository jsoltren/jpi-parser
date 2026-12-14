import sys
import json
from jpi_parser.parser import JPIParser

def main():
    if len(sys.argv) < 2:
        print("Usage: jpi-parse <file> [--csv <output_path>]")
        sys.exit(1)
    
    file = sys.argv[1]
    csv_path = None
    if "--csv" in sys.argv:
        idx = sys.argv.index("--csv")
        if idx + 1 < len(sys.argv):
            csv_path = sys.argv[idx+1]
    
    parser = JPIParser(file)
    try:
        res = parser.parse(csv_path=csv_path)
        if res:
            print(json.dumps(res, indent=2))
        else:
            print("No data.")
    except Exception as e:
        import traceback
        traceback.print_exc()
        print(f"Error: {e}")
        sys.exit(1)

if __name__ == "__main__":
    main()
