"""Vary numerical controls independently on the same linear-launch scenario."""

from itertools import product

from common import arguments, run_suite

# Project convergence experiments, not changes to empirical physics parameters.
VARIANTS = {
    "baseline": {},
    "half_timestep": {"dt_max": 31250.0},
    "tight_leap": {"leap_epsilon": 0.0025},
    "double_response_samples": {"response_samples": 65536},
    "double_response_resolution": {"response_resolution": 128},
    "other_response_seed": {"response_seed": 732},
}


def main():
    parser = arguments(__doc__, growth=(50,), pmd=(0.9,), seeds=(42, 43, 44))
    parser.add_argument(
        "--variants", nargs="+", choices=VARIANTS, default=list(VARIANTS)
    )
    args = parser.parse_args()
    cases = [
        dict(
            scenario="linear",
            growth_years=growth,
            nfl_years=args.nfl_years,
            pmd=pmd,
            seed=seed,
            variant=variant,
            numerics=VARIANTS[variant],
        )
        for growth, pmd, seed, variant in product(
            args.growth_years, args.pmd, args.seeds, args.variants
        )
    ]
    run_suite("numerics", args, cases)


if __name__ == "__main__":
    main()
