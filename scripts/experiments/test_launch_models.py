"""Repeat the growth experiment with the other existing launch configurations."""

from itertools import product

from common import arguments, run_suite


def main():
    parser = arguments(__doc__)
    parser.add_argument(
        "--models",
        nargs="+",
        choices=("constant", "linear", "moderate", "high"),
        default=["constant", "moderate", "high"],
    )
    args = parser.parse_args()
    cases = [
        dict(
            scenario=model,
            growth_years=growth,
            nfl_years=args.nfl_years,
            pmd=pmd,
            seed=seed,
        )
        for model, growth, pmd, seed in product(
            args.models, args.growth_years, args.pmd, args.seeds
        )
    ]
    run_suite("launch_models", args, cases)


if __name__ == "__main__":
    main()
