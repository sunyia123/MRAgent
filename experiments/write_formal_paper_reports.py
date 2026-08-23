from __future__ import annotations

import argparse

from experience_control.reporting.formal_delivery import write_formal_paper_reports


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate the six final paper reports from one complete formal commit."
    )
    parser.add_argument("--commit", required=True)
    args = parser.parse_args()
    for path in write_formal_paper_reports(args.commit):
        print(path)


if __name__ == "__main__":
    main()
