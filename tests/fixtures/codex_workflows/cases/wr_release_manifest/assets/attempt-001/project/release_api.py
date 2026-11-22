from release_graph import ordered_closure
from release_format import manifest
def build_release(packages, roots):
    return manifest(packages, ordered_closure(packages, roots))
