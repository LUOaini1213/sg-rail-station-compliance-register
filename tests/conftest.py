"""Test settings. Mutation runs skip Hypothesis's shrinking phase: a failure is all they need."""
import os

from hypothesis import Phase, settings

settings.register_profile("mutation", phases=[Phase.explicit, Phase.reuse, Phase.generate], deadline=None)
settings.register_profile("default", deadline=None)
settings.load_profile("mutation" if os.environ.get("STATIONREG_MUTATION") else "default")
