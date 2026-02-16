import argparse
import pathlib
import pprint
import sys

if __package__ is None or __package__ == "":
    sys.path.append(str(pathlib.Path(__file__).resolve().parents[1]))

from app.agent import run_agent, run_collectors_test


def main() -> None:
    parser = argparse.ArgumentParser(description="Local Growth Intelligence Agent MVP1")
    subparsers = parser.add_subparsers(dest="command")

    subparsers.add_parser("run", help="Run one full intelligence cycle")
    subparsers.add_parser("test", help="Run collectors only and print sample items")
    args = parser.parse_args()

    if args.command == "run":
        result = run_agent()
        print("Run complete")
        print(f"Items collected: {result['items_collected']}")
        print(f"Items analyzed: {result['items_analyzed']}")
        print(f"Ideas generated: {result['ideas']}")
        print(f"Marketplace products: {result['marketplace_products']}")
        print(f"Seeds processed: {result['seeds_processed']}")
        print(f"Cross-market matches: {result['cross_market_matches']}")
        print(f"MARKETPLACE_PRODUCTS rows: {result['marketplace_rows']}")
        print(f"PRICE_COMPARISON rows: {result['price_rows']}")
        print(f"Report: {result['outputs']['report']}")
        print(f"Ideas CSV: {result['outputs']['ideas']}")
        print(f"Memory: {result['outputs']['memory']}")
        print(f"Excel: {result['outputs']['excel']}")
        return

    if args.command == "test":
        result = run_collectors_test()
        print("Collector test complete")
        print("Test 1:", "PASS" if result["test_1"]["passed"] else "FAIL")
        print(f"- {result['test_1']['name']}")
        print(f"- Expected: {result['test_1']['expected']}")
        print(f"- Actual: {result['test_1']['actual']}")
        print("Test 2:", "PASS" if result["test_2"]["passed"] else "FAIL")
        print(f"- {result['test_2']['name']}")
        print(f"- Expected: {result['test_2']['expected']}")
        print(f"- Actual: {result['test_2']['actual']}")
        print("Test 3:", "PASS" if result["test_3"]["passed"] else "FAIL")
        print(f"- {result['test_3']['name']}")
        print(f"- Expected: {result['test_3']['expected']}")
        print(f"- Actual: {result['test_3']['actual']}")
        print("Test 4:", "PASS" if result["test_4"]["passed"] else "FAIL")
        print(f"- {result['test_4']['name']}")
        print(f"- Expected: {result['test_4']['expected']}")
        print(f"- Actual: {result['test_4']['actual']}")
        print("Test 5:", "PASS" if result["test_5"]["passed"] else "FAIL")
        print(f"- {result['test_5']['name']}")
        print(f"- Expected: {result['test_5']['expected']}")
        print(f"- Actual: {result['test_5']['actual']}")
        print("Excel Structure:", "PASS" if result["excel"]["passed"] else "FAIL")
        print(f"- File: {result['excel']['file']}")
        print(f"- Sheet names: {result['excel']['sheet_names']}")
        print(f"- Expected sheets: {result['excel']['expected_sheets']}")
        print(f"- MARKETPLACE_PRODUCTS rows: {result['excel']['marketplace_rows']}")
        print(f"- PRICE_COMPARISON rows: {result['excel']['price_rows']}")
        print("Marketplace sample products:")
        pprint.pprint(result["test_1"]["sample"])
        return

    parser.print_help()


if __name__ == "__main__":
    main()
