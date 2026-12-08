# Test project of tlc_runs: the runs of the folder mc/m (tlc_runs_scripts is
# set by the test, it is the folder scripts/tla of the repository).

project = "tlc_runs"
extensions = ["tla_domain", "tlc_runs", "sphinx_design"]
exclude_patterns = ["_build"]
tla_spec_paths = ["mc/m"]
tla_prose_links = [(r"\bFOO\b", "code")]
tlc_runs_suite = "mc"
tlc_results_dir = "tlc-out"
tlc_trace_step = {"y": ["a", "b"]}
