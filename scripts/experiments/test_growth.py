"""Linear launches, then 100 years without launches: 60 independent runs."""

from itertools import product

from common import arguments, run_suite


def main():
    args = arguments(__doc__).parse_args()
    cases = [
        dict(
            scenario="linear",
            growth_years=growth,
            nfl_years=args.nfl_years,
            pmd=pmd,
            seed=seed,
        )
        for growth, pmd, seed in product(args.growth_years, args.pmd, args.seeds)
    ]
    run_suite("growth", args, cases)


if __name__ == "__main__":
    main()
