"""Split a matrix of the shared planner or rotation ($MATRIX) into step outputs, as "name=value" lines:

containers  the matrix of platform-legs.yml, empty when there is nothing for it
cross       whether cross.yml, whose target is the tested set itself, is asked for
"""

import json
import os


def split(matrix: str) -> str:
    legs = json.loads(matrix)["include"]
    containers = [leg for leg in legs if leg["method"] != "cross"]
    text = json.dumps({"include": containers}, separators=(",", ":")) if containers else ""
    return f"containers={text}\ncross={'true' if len(containers) < len(legs) else 'false'}"


if __name__ == "__main__":
    print(split(os.environ["MATRIX"]))
