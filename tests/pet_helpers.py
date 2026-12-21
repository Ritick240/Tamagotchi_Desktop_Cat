"""Shared builders for tests that need a real PetWindow + Pet (needs the `qapp` fixture)."""
import random


class QuietNotifier:
    """Stands in for Notifier: never shows a toast, remembers the last one."""
    enabled = True
    last = None

    def toast(self, *a, **k):
        self.last = a
        return False


def make_pet(tmp_path, seed=None):
    from byte_pet.brain import Brain
    from byte_pet.pet import Pet
    from byte_pet.pet_window import PetWindow
    from byte_pet.settings import Settings
    from byte_pet.world import World

    rng = random.Random(seed) if seed is not None else None
    w = PetWindow(Settings(), World(), Brain(40, rng))
    return Pet(w, QuietNotifier(), tmp_path / "state.json")
