"""Thirty no-launch controls, each observed at years 130 and 150."""

from itertools import product

from common import arguments, run_suite


def main():
    parser = arguments(__doc__, growth=None, nfl=None)
    parser.add_argument("--end-years", type=float, nargs="+", default=[130, 150])
    args = parser.parse_args()
    cases = [
        dict(
            scenario="none",
            growth_years=0,
            nfl_years=max(args.end_years),
            endpoints=args.end_years,
            pmd=pmd,
            seed=seed,
        )
        for pmd, seed in product(args.pmd, args.seeds)
    ]
    run_suite("no_launch", args, cases)


if __name__ == "__main__":
    main()
