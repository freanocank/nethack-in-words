"""Replay the additional comparison including the complete-phrase alternative."""

from experiments.round37.evaluate import SELECTION, SIZES
from experiments.round37.snapshots import INPUTS
from experiments.verify_trials import Trials


class Selection(Trials):
    @property
    def report(self):
        return super().report.with_name("selection.json")


if __name__ == "__main__":
    Selection("round37", {"voice": "dd8af9c"}, SELECTION, INPUTS, SIZES).main()
