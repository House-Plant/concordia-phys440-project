"""Same collision policy as minimal_config, but no tau leaping."""
from tools.collision.config.minimal_config import *  # noqa: F403

sampling = "compiled"
hybrid = False
adaptive_hybrid = False
# Surviving-target reuse is deliberately inherited unchanged to isolate tau.
