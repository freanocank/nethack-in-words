"""Check scripted multi-turn selections against each archived client."""

from experiments.round20.snapshots import INPUTS
from experiments.round22.evaluate import MODES, SIZES
from experiments.verify_trials import Trials

FIRST = dict(blind="c799037", order="66824c1", supper="9c226d0", pantry="e11062c")
MODELS = (*INPUTS, "round21/model/light.json")

if __name__ == "__main__":
    Trials("round22", FIRST, MODES, MODELS, SIZES).main()
