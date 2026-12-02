import numpy as np

# Keep these identifiers stable when adding or reordering modules.
stream_ids = {
    "initialization": 0,
    "source_sink": 10,
    "collision": 20,
    "fragmentation": 30,
    "atmosphere": 40,
}


# Class that defines a random number generator function stream for each component
# random generator object can be accessed from the get() method, with the component token taken as a string argument
class RandomStreams:
    def __init__(self, seed: int):
        self._streams = {
            name: np.random.Generator(
                np.random.PCG64(np.random.SeedSequence([stream_id, seed]))
            )
            for name, stream_id in stream_ids.items()
        }

    def get(self, component: str) -> np.random.Generator:
        return self._streams[component]

    def get_shell(self, component: str, shell: int) -> np.random.Generator:
        """Independent, checkpointable shell streams for parallel physics.

        SeedSequence entropy is retained by PCG64. The extra domain tag keeps
        shell streams separate from the established whole-component streams.
        """
        if not hasattr(self, "_shell_streams"):
            self._shell_streams = {}
        key = (component, shell)
        if key not in self._shell_streams:
            entropy = self._streams[component].bit_generator.seed_seq.entropy
            self._shell_streams[key] = np.random.default_rng(
                np.random.SeedSequence([*entropy, 1, shell])
            )
        return self._shell_streams[key]
