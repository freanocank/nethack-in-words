"""Exercise all frozen stop cases in disposable NetHack games with keep requests enabled."""

from experiments.round8.refusals import run
from experiments.round9.evaluate import suites

if __name__ == "__main__":
    run(suites(), reserves=True)
